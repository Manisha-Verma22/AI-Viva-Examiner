"""Live viva sessions: start, answer, finish, proctoring events.

This file only stores things and calls the Supervisor. All the thinking
(planning, questions, scoring, tracking, deciding, reporting) happens in the
separate agents under app/agents, which the Supervisor connects together.
"""

import copy
import datetime as dt
import logging
from dataclasses import asdict
from pathlib import Path

from fastapi import APIRouter, Depends, File, Form, HTTPException, UploadFile, status
from starlette.concurrency import run_in_threadpool
from sqlalchemy import select
from sqlalchemy.orm import Session
from sqlalchemy.orm.attributes import flag_modified

from ..agents import get_supervisor
from ..agents.contracts import (
    DIMENSIONS,
    StudentModel,
    TurnSummary,
    VivaContext,
    VivaPlan,
)
from ..agents.material import load_excerpt
from ..config import settings
from ..database import get_db
from ..deps import require_role
from ..models import (
    AgentRun,
    ProctorEvent,
    QuestionRecord,
    SessionState,
    SessionTurn,
    TurnAudio,
    User,
    Viva,
    VivaResult,
    VivaSession,
)
from ..speech import stt
from ..schemas import (
    AnswerIn,
    AnswerOut,
    EventIn,
    FinishOut,
    MessageOut,
    SessionQuestionOut,
    SessionStartOut,
)

log = logging.getLogger("elysian.sessions")

router = APIRouter(prefix="/api", tags=["viva sessions"])

student_only = require_role("student")

supervisor = get_supervisor()

METRIC_LABELS = {
    "knowledge": "Knowledge",
    "depth": "Depth",
    "communication": "Communication",
    "problem_solving": "Problem Solving",
}


AUDIO_EXTENSIONS = {
    "webm": ".webm",
    "ogg": ".ogg",
    "mp4": ".m4a",
    "mpeg": ".mp3",
    "wav": ".wav",
}
MAX_AUDIO_BYTES = 15 * 1024 * 1024


def _utc_now() -> dt.datetime:
    return dt.datetime.now(dt.timezone.utc).replace(tzinfo=None)


# ----------------------------- Helpers -----------------------------


def _turns(db: Session, session_id: int) -> list[SessionTurn]:
    return list(
        db.scalars(
            select(SessionTurn)
            .where(SessionTurn.session_id == session_id)
            .order_by(SessionTurn.position)
        ).all()
    )


def _own_session(db: Session, student: User, session_id: int) -> VivaSession:
    session = db.get(VivaSession, session_id)

    if (
        session is None
        or session.student_id != student.id
        or session.institution_id != student.institution_id
    ):
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Session not found.")

    return session


def _build_context(db: Session, session: VivaSession) -> VivaContext:
    viva = session.viva
    turns = _turns(db, session.id)

    material = None

    if viva.material is not None:
        path = (
            settings.upload_dir
            / str(viva.institution_id)
            / viva.material.stored_name
        )
        material = load_excerpt(path)

    return VivaContext(
        subject=viva.subject,
        department=viva.department,
        course=viva.course,
        semester=viva.semester,
        duration_minutes=viva.duration_minutes,
        question_limit=session.question_limit,
        material_text=material,
        asked=[(turn.question, turn.topic) for turn in turns],
        history=[
            TurnSummary(
                question=turn.question,
                topic=turn.topic,
                answer=turn.answer or "",
                score=turn.score or 0,
                max_score=turn.max_score,
                feedback=turn.feedback or "",
            )
            for turn in turns
            if turn.answer is not None
        ],
    )


def _question_out(turn: SessionTurn, session: VivaSession) -> SessionQuestionOut:
    return SessionQuestionOut(
        id=turn.id,
        number=turn.position,
        total=session.question_limit,
        text=turn.question,
        topic=turn.topic or session.viva.subject,
    )


def _save_traces(
    db: Session, session_id: int, position: int | None, traces: list[dict]
) -> None:
    for trace in traces:
        db.add(
            AgentRun(
                session_id=session_id,
                turn_position=position,
                agent=str(trace.get("agent", ""))[:40],
                source=str(trace.get("source", "rules"))[:20],
                duration_ms=int(trace.get("ms", 0)),
                note=str(trace.get("note", ""))[:300],
            )
        )


def _state_for(db: Session, session: VivaSession) -> SessionState | None:
    return db.scalar(
        select(SessionState).where(SessionState.session_id == session.id)
    )


def _add_turn(db: Session, session: VivaSession, position: int, question) -> SessionTurn:
    turn = SessionTurn(
        session_id=session.id,
        position=position,
        topic=question.topic[:120],
        question=question.text[:1000],
    )
    db.add(turn)
    db.flush()
    return turn


def _finalize(db: Session, session: VivaSession) -> VivaResult | None:
    """Turn the answered questions into a saved result."""
    answered = [turn for turn in _turns(db, session.id) if turn.answer is not None]
    now = _utc_now()

    if not answered:
        session.status = "abandoned"
        session.finished_at = now
        db.commit()
        return None

    total = sum(turn.score or 0 for turn in answered)
    maximum = sum(turn.max_score for turn in answered) or 1
    overall = round(total / maximum * 100)

    metrics: dict[str, int] = {}

    for key in DIMENSIONS:
        values = [
            float((turn.dims or {}).get(key))
            for turn in answered
            if isinstance((turn.dims or {}).get(key), (int, float))
        ]
        average = sum(values) / len(values) if values else total / len(answered)
        metrics[METRIC_LABELS[key]] = round(average / 10 * 100)

    duration = max(0, int((now - session.started_at).total_seconds()))

    result = VivaResult(
        institution_id=session.institution_id,
        viva_id=session.viva_id,
        student_id=session.student_id,
        overall_score=overall,
        duration_seconds=duration,
        metrics=metrics,
        completed_at=dt.datetime.now(),
    )

    for index, turn in enumerate(answered):
        result.questions.append(
            QuestionRecord(
                position=index,
                question=turn.question,
                answer=(turn.answer or "")[:4000],
                score=turn.score or 0,
                max_score=turn.max_score,
            )
        )

    db.add(result)
    db.flush()

    session.status = "completed"
    session.finished_at = now
    session.result_id = result.id
    db.commit()
    db.refresh(result)

    return result


# ----------------------------- Endpoints -----------------------------


@router.post("/student/vivas/{viva_id}/start", response_model=SessionStartOut)
def start_session(
    viva_id: int,
    student: User = Depends(student_only),
    db: Session = Depends(get_db),
):
    viva = db.get(Viva, viva_id)

    if (
        viva is None
        or viva.institution_id != student.institution_id
        or viva.batch != student.batch
        or viva.status != "scheduled"
    ):
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Viva not found.")

    if viva.viva_date > dt.date.today():
        raise HTTPException(
            status.HTTP_409_CONFLICT, "This viva has not opened yet."
        )

    already_done = db.scalar(
        select(VivaResult.id).where(
            VivaResult.viva_id == viva.id, VivaResult.student_id == student.id
        )
    )

    if already_done is not None:
        raise HTTPException(
            status.HTTP_409_CONFLICT, "You have already completed this viva."
        )

    session = db.scalar(
        select(VivaSession).where(
            VivaSession.viva_id == viva.id,
            VivaSession.student_id == student.id,
            VivaSession.status == "active",
        )
    )

    if session is None:
        session = VivaSession(
            institution_id=student.institution_id,
            viva_id=viva.id,
            student_id=student.id,
            question_limit=settings.viva_question_limit,
        )
        db.add(session)
        db.commit()
        db.refresh(session)

    turns = _turns(db, session.id)
    open_turn = next((turn for turn in turns if turn.answer is None), None)
    state = _state_for(db, session)

    if open_turn is None and len(turns) >= session.question_limit:
        _finalize(db, session)
        raise HTTPException(
            status.HTTP_409_CONFLICT, "You have already completed this viva."
        )

    # Nothing planned yet (new session): the agents plan and ask question 1
    if state is None or open_turn is None:
        ctx = _build_context(db, session)
        outcome = supervisor.start(ctx)

        if state is None:
            state = SessionState(
                session_id=session.id,
                plan=outcome["plan"].to_dict(),
                model=outcome["model"].to_dict(),
                control=outcome["control"],
            )
            db.add(state)

        if open_turn is None:
            open_turn = _add_turn(
                db, session, len(turns) + 1, outcome["next_question"]
            )

        _save_traces(db, session.id, None, outcome["traces"])
        db.commit()
        db.refresh(open_turn)

    return SessionStartOut(
        session_id=session.id,
        subject=viva.subject,
        teacher_name=viva.teacher.name,
        duration_minutes=viva.duration_minutes,
        total_questions=session.question_limit,
        question=_question_out(open_turn, session),
    )


TRANSITIONS = {
    "follow_up": [
        "Let me ask that in a simpler way.",
        "Let's step back for a moment.",
    ],
    "probe": [
        "I'd like to clarify something you said.",
        "Let's look at that point a little more closely.",
    ],
    "deepen": [
        "That was a good answer. Let's go a little deeper.",
        "Nicely put. Let me stretch that a bit further.",
    ],
    "next": [
        "Alright. Let's continue.",
        "Good. Next question.",
        "Okay. Let's move on.",
    ],
}


def _transition(action: str, topic: str, previous_topic: str, position: int) -> str:
    """A short spoken lead-in so the viva sounds like a conversation."""
    options = TRANSITIONS.get(action, TRANSITIONS["next"])
    line = options[position % len(options)]

    if action == "next" and topic and topic != previous_topic:
        line = f"Let's move on to {topic}."

    return line


def _open_turn(db: Session, student: User, session_id: int, question_id: int):
    session = _own_session(db, student, session_id)

    if session.status != "active":
        raise HTTPException(status.HTTP_409_CONFLICT, "This viva has ended.")

    turn = db.get(SessionTurn, question_id)

    if turn is None or turn.session_id != session.id:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Question not found.")

    if turn.answer is not None:
        raise HTTPException(
            status.HTTP_409_CONFLICT, "This question was already answered."
        )

    return session, turn


def _apply_answer(
    db: Session,
    session: VivaSession,
    turn: SessionTurn,
    answer_text: str,
    speech_seconds: float | None,
) -> AnswerOut:
    """Run the agents on one answer and prepare what ELYSIAN says next."""
    state = _state_for(db, session)

    if state is None:
        raise HTTPException(
            status.HTTP_409_CONFLICT,
            "This viva was not set up correctly. Please restart it.",
        )

    ctx = _build_context(db, session)

    # Copies, so the stored JSON is replaced (not edited in place) on save
    plan = VivaPlan.from_dict(copy.deepcopy(state.plan))
    model = StudentModel.from_dict(copy.deepcopy(state.model))
    control = copy.deepcopy(state.control)

    outcome = supervisor.answer(
        ctx,
        plan,
        model,
        control,
        question=turn.question,
        topic=turn.topic,
        answer=answer_text,
        answered=len(ctx.history) + 1,
        speech_seconds=speech_seconds,
    )

    evaluation = outcome["evaluation"]

    turn.answer = answer_text
    turn.score = evaluation.score
    turn.max_score = evaluation.max_score
    turn.feedback = evaluation.feedback[:1000]
    turn.dims = evaluation.dims
    turn.answered_at = _utc_now()

    state.plan = outcome["plan"].to_dict()
    state.model = outcome["model"].to_dict()
    state.control = outcome["control"]
    flag_modified(state, "plan")
    flag_modified(state, "model")
    flag_modified(state, "control")

    _save_traces(db, session.id, turn.position, outcome["traces"])

    decision = outcome["decision"]

    if decision.action == "finish":
        db.commit()
        return AnswerOut(finished=True)

    next_question = outcome["next_question"]
    next_turn = _add_turn(db, session, len(ctx.asked) + 1, next_question)
    db.commit()
    db.refresh(next_turn)

    return AnswerOut(
        finished=False,
        question=_question_out(next_turn, session),
        transition=_transition(
            decision.action, next_question.topic, turn.topic, next_turn.position
        ),
    )


@router.post("/sessions/{session_id}/answer", response_model=AnswerOut)
def submit_answer(
    session_id: int,
    payload: AnswerIn,
    student: User = Depends(student_only),
    db: Session = Depends(get_db),
):
    """A typed answer."""
    session, turn = _open_turn(db, student, session_id, payload.question_id)

    result = _apply_answer(
        db, session, turn, payload.answer.strip(), payload.speech_seconds
    )
    result.heard = payload.answer.strip()
    result.transcriber = "typed"

    return result


def _store_audio(
    db: Session, session: VivaSession, turn: SessionTurn, data: bytes, mime: str
) -> Path:
    extension = next(
        (ext for key, ext in AUDIO_EXTENSIONS.items() if key in mime), ".webm"
    )
    folder = (
        settings.upload_dir
        / "recordings"
        / str(session.institution_id)
        / str(session.id)
    )
    folder.mkdir(parents=True, exist_ok=True)

    stored_name = f"{turn.id}{extension}"
    target = folder / stored_name
    target.write_bytes(data)

    existing = db.scalar(select(TurnAudio).where(TurnAudio.turn_id == turn.id))

    if existing is None:
        db.add(
            TurnAudio(
                session_id=session.id,
                turn_id=turn.id,
                stored_name=stored_name,
                mime=mime or "audio/webm",
                size_bytes=len(data),
            )
        )
    else:
        existing.stored_name = stored_name
        existing.mime = mime or "audio/webm"
        existing.size_bytes = len(data)

    db.commit()

    return target


def _voice_pipeline(
    db: Session,
    student: User,
    session_id: int,
    question_id: int,
    data: bytes,
    mime: str,
    browser_text: str,
    speech_seconds: float | None,
) -> AnswerOut:
    session, turn = _open_turn(db, student, session_id, question_id)

    browser_text = browser_text.strip()[:4000]
    final_text = browser_text
    engine = "browser" if browser_text else "none"
    traces: list[dict] = []

    # 1. Always keep the recording, then transcribe it properly
    if len(data) > 1000:
        path = _store_audio(db, session, turn, data, mime)

        spoke = speech_seconds is None or speech_seconds >= 0.8

        if spoke:
            state = _state_for(db, session)
            topics = (
                [slot["topic"] for slot in (state.plan or {}).get("slots", [])]
                if state
                else []
            )
            prompt = (
                f"A university viva on {session.viva.subject}. "
                f"Topics: {', '.join(dict.fromkeys(topics))}."
            )

            text, provider, milliseconds = stt.transcribe(path, prompt)

            if text:
                final_text = text.strip()[:4000]
                engine = provider
                traces.append(
                    {
                        "agent": "transcriber",
                        "source": "ai" if provider == "groq" else "rules",
                        "ms": milliseconds,
                        "note": f"{provider} speech-to-text, {len(final_text.split())} words",
                    }
                )

    if not traces and final_text:
        traces.append(
            {
                "agent": "transcriber",
                "source": "rules",
                "ms": 0,
                "note": "browser live captions",
            }
        )

    answer_text = final_text or "No answer given."

    if traces:
        _save_traces(db, session.id, turn.position, traces)
        db.commit()

    result = _apply_answer(db, session, turn, answer_text, speech_seconds)
    result.heard = final_text
    result.transcriber = engine

    return result


@router.post("/sessions/{session_id}/answer-voice", response_model=AnswerOut)
async def submit_voice_answer(
    session_id: int,
    question_id: int = Form(...),
    transcript: str = Form(""),
    speech_seconds: float | None = Form(None),
    file: UploadFile | None = File(None),
    student: User = Depends(student_only),
    db: Session = Depends(get_db),
):
    """A spoken answer: save the recording, transcribe it, score it."""
    data = b""
    mime = ""

    if file is not None:
        mime = (file.content_type or "").split(";")[0].strip().lower()

        if mime and not (mime.startswith("audio/") or mime == "video/webm"):
            raise HTTPException(
                status.HTTP_400_BAD_REQUEST, "Please send an audio recording."
            )

        chunks: list[bytes] = []
        size = 0

        while True:
            chunk = await file.read(1024 * 1024)

            if not chunk:
                break

            size += len(chunk)

            if size > MAX_AUDIO_BYTES:
                raise HTTPException(
                    status.HTTP_413_REQUEST_ENTITY_TOO_LARGE,
                    "That recording is too large.",
                )

            chunks.append(chunk)

        data = b"".join(chunks)

    return await run_in_threadpool(
        _voice_pipeline,
        db,
        student,
        session_id,
        question_id,
        data,
        mime,
        transcript,
        speech_seconds,
    )


@router.post("/sessions/{session_id}/finish", response_model=FinishOut)
def finish_session(
    session_id: int,
    student: User = Depends(student_only),
    db: Session = Depends(get_db),
):
    session = _own_session(db, student, session_id)

    # Calling finish twice is safe: return the saved result
    if session.status == "completed" and session.result_id:
        existing = db.get(VivaResult, session.result_id)

        if existing is not None:
            return FinishOut(
                result_id=existing.id,
                overall=existing.overall_score,
                answered=len(existing.questions),
            )

    if session.status != "active":
        raise HTTPException(status.HTTP_409_CONFLICT, "This viva has ended.")

    result = _finalize(db, session)

    if result is None:
        raise HTTPException(
            status.HTTP_409_CONFLICT,
            "No answers were recorded, so no result was saved.",
        )

    # Proctor + report agents. The result is already saved, so a problem
    # here can never lose the student's work.
    try:
        state = _state_for(db, session)

        if state is not None:
            ctx = _build_context(db, session)
            events = [
                {"type": event.event_type, "detail": event.detail}
                for event in db.scalars(
                    select(ProctorEvent).where(ProctorEvent.session_id == session.id)
                ).all()
            ]
            turns = [
                {
                    "position": turn.position,
                    "answer": turn.answer or "",
                    "seconds": (
                        int((turn.answered_at - turn.asked_at).total_seconds())
                        if turn.answered_at and turn.asked_at
                        else None
                    ),
                }
                for turn in _turns(db, session.id)
                if turn.answer is not None
            ]

            outcome = supervisor.finish(
                ctx,
                StudentModel.from_dict(copy.deepcopy(state.model)),
                events,
                turns,
                result.overall_score,
            )

            state.proctor = asdict(outcome["proctor"])
            state.report = asdict(outcome["report"])
            _save_traces(db, session.id, None, outcome["traces"])
            db.commit()
    except Exception:  # noqa: BLE001
        log.exception("Proctor/report agents failed; result was still saved.")
        db.rollback()

    return FinishOut(
        result_id=result.id,
        overall=result.overall_score,
        answered=len(result.questions),
    )


@router.post("/sessions/{session_id}/events", response_model=MessageOut)
def log_event(
    session_id: int,
    payload: EventIn,
    student: User = Depends(student_only),
    db: Session = Depends(get_db),
):
    session = _own_session(db, student, session_id)

    db.add(
        ProctorEvent(
            session_id=session.id,
            event_type=payload.type.strip()[:40],
            detail=payload.detail[:300],
        )
    )
    db.commit()

    return MessageOut(message="Event recorded.")





@router.post("/sessions/{session_id}/turns/{turn_id}/audio", response_model=MessageOut)
async def upload_answer_audio(
    session_id: int,
    turn_id: int,
    file: UploadFile = File(...),
    student: User = Depends(student_only),
    db: Session = Depends(get_db),
):
    """Save the recording of a spoken answer so the teacher can listen to it."""
    session = _own_session(db, student, session_id)
    turn = db.get(SessionTurn, turn_id)

    if turn is None or turn.session_id != session.id:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Question not found.")

    mime = (file.content_type or "").split(";")[0].strip().lower()

    if not (mime.startswith("audio/") or mime == "video/webm"):
        raise HTTPException(
            status.HTTP_400_BAD_REQUEST, "Please upload an audio recording."
        )

    extension = next(
        (ext for key, ext in AUDIO_EXTENSIONS.items() if key in mime), ".webm"
    )

    folder = (
        settings.upload_dir
        / "recordings"
        / str(session.institution_id)
        / str(session.id)
    )
    folder.mkdir(parents=True, exist_ok=True)

    stored_name = f"{turn.id}{extension}"
    target = folder / stored_name
    size = 0
    too_big = False

    with open(target, "wb") as output:
        while True:
            chunk = await file.read(1024 * 1024)

            if not chunk:
                break

            size += len(chunk)

            if size > MAX_AUDIO_BYTES:
                too_big = True
                break

            output.write(chunk)

    if too_big:
        target.unlink(missing_ok=True)
        raise HTTPException(
            status.HTTP_413_REQUEST_ENTITY_TOO_LARGE,
            "That recording is too large.",
        )

    existing = db.scalar(select(TurnAudio).where(TurnAudio.turn_id == turn.id))

    if existing is None:
        db.add(
            TurnAudio(
                session_id=session.id,
                turn_id=turn.id,
                stored_name=stored_name,
                mime=mime or "audio/webm",
                size_bytes=size,
            )
        )
    else:
        existing.stored_name = stored_name
        existing.mime = mime or "audio/webm"
        existing.size_bytes = size

    db.commit()

    return MessageOut(message="Recording saved.")
