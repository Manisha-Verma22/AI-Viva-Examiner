import {
  useEffect,
  useMemo,
  useRef,
  useState,
  type CSSProperties,
} from "react";
import { useNavigate } from "react-router-dom";
import { Clock3, Mic, PhoneOff, Repeat2 } from "lucide-react";

import { useViva } from "./store";
import {
  api,
  getUser,
  messageOf,
  type AnswerResult,
  type SessionQuestion,
  type SessionStart,
} from "./api";
import {
  AnswerListener,
  getMicStream,
  loadVoices,
  pickVoice,
  prefetchSpeech,
  speak,
  speakNeural,
  speechChunks,
  stopSpeaking,
  unlockSpeech,
  voiceSupport,
  type ListenResult,
} from "./voice";

/* ---------------------------------------------------------
   Spoken viva with ELYSIAN

   - ELYSIAN speaks with a natural server voice (browser voice as backup)
   - The student answers out loud; the answer is recorded and the server
     turns it into text (Whisper), so what is scored is what was said
   - The end of an answer is detected from sound, with a visible countdown
   - All thinking happens in the backend agents (app/agents)
--------------------------------------------------------- */

const VIVA_KEY = "elysian.viva";

const SILENCE_MS = 4500; // a pause this long ends the answer
const NO_SPEECH_MS = 30000; // nothing said for this long: move on
const MAX_ANSWER_MS = 180000; // longest single answer

const ACKS = ["Thank you.", "Understood.", "Noted."];
const NO_ANSWER_LINE = "That's alright. Let's move on.";

type Phase =
  | "loading"
  | "ready"
  | "speaking"
  | "listening"
  | "thinking"
  | "typing"
  | "ending"
  | "ended";

const TURN: Record<Phase, string> = {
  loading: "Getting your viva ready…",
  ready: "",
  speaking: "ELYSIAN is speaking",
  listening: "Your turn: speak now",
  thinking: "ELYSIAN is thinking…",
  typing: "Your turn: type your answer",
  ending: "Wrapping up…",
  ended: "",
};

function Logo() {
  return (
    <div className="logo">
      ELYSIAN<span>.</span>
    </div>
  );
}

function firstNameOf(fullName: string): string {
  const parts = fullName
    .replace(/^(dr|prof)\.?\s+/i, "")
    .trim()
    .split(/\s+/);

  return parts[0] || "there";
}

function pick<T>(items: T[]): T {
  return items[Math.floor(Math.random() * items.length)];
}

export default function LiveInterview() {
  const navigate = useNavigate();
  const storedCamera = useViva((state) => state.camera);
  const screen = useViva((state) => state.screen);

  const support = useMemo(() => voiceSupport(), []);
  const firstName = firstNameOf(getUser()?.name ?? "");

  const [phase, setPhaseState] = useState<Phase>("loading");
  const [session, setSession] = useState<SessionStart | null>(null);
  const [question, setQuestion] = useState<SessionQuestion | null>(null);
  const [topics, setTopics] = useState<string[]>([]);
  const [shown, setShown] = useState("");
  const [transcript, setTranscript] = useState("");
  const [heard, setHeard] = useState("");
  const [level, setLevel] = useState(0);
  const [spoken, setSpoken] = useState(false);
  const [silenceLeft, setSilenceLeft] = useState<number | null>(null);
  const [seconds, setSeconds] = useState(0);
  const [timerOn, setTimerOn] = useState(false);
  const [answered, setAnswered] = useState(0);
  const [typed, setTypedState] = useState(!support.record);
  const [typedText, setTypedText] = useState("");
  const [voiceKind, setVoiceKind] = useState<"neural" | "browser">("neural");
  const [voices, setVoices] = useState<SpeechSynthesisVoice[]>([]);
  const [voiceName, setVoiceName] = useState("");
  const [error, setError] = useState("");
  const [toast, setToast] = useState("");
  const [liveCamera, setLiveCamera] = useState<MediaStream | null>(null);
  const [cameraFailed, setCameraFailed] = useState(false);
  const [cameraTick, setCameraTick] = useState(0);

  const videoRef = useRef<HTMLVideoElement>(null);

  // Mutable state used by the long-running conversation loop
  const phaseRef = useRef<Phase>("loading");
  const sessionRef = useRef<SessionStart | null>(null);
  const questionRef = useRef<SessionQuestion | null>(null);
  const micRef = useRef<MediaStream | null>(null);
  const voiceRef = useRef<SpeechSynthesisVoice | null>(null);
  const neuralRef = useRef(true);
  const listenerRef = useRef<AnswerListener | null>(null);
  const typedRef = useRef(!support.record);
  const typedResolveRef = useRef<((text: string) => void) | null>(null);
  const spokenRef = useRef(false);
  const revealRef = useRef(0);
  const aliveRef = useRef(true);
  const startedRef = useRef(false);
  const finishedRef = useRef(false);

  const go = (next: Phase) => {
    phaseRef.current = next;
    setPhaseState(next);
  };

  const setTyped = (value: boolean) => {
    typedRef.current = value;
    setTypedState(value);
  };

  const backToDashboard = () => {
    sessionStorage.removeItem(VIVA_KEY);
    useViva.getState().reset();
    navigate("/student");
  };

  /* ----------------------------- ELYSIAN speaking ----------------------------- */

  /* Shows a sentence word by word, paced to the length of its audio */
  const revealSegment = (
    base: string,
    segment: string,
    milliseconds: number | null,
  ) => {
    window.clearInterval(revealRef.current);

    const words = segment.split(/\s+/);
    const perWord = milliseconds
      ? Math.min(600, Math.max(110, milliseconds / words.length))
      : 380;

    let count = 0;

    revealRef.current = window.setInterval(() => {
      count += 1;
      setShown(`${base} ${words.slice(0, count).join(" ")}`.trim());

      if (count >= words.length) window.clearInterval(revealRef.current);
    }, perWord);
  };

  const speakWithBrowserVoice = async (base: string, text: string) => {
    if (!text) return;

    revealSegment(base, text, (text.split(/\s+/).length / 2.6) * 1000);

    if (support.speak) {
      await speak(text, voiceRef.current);
    } else {
      await new Promise((resolve) =>
        window.setTimeout(resolve, text.split(/\s+/).length * 350),
      );
    }
  };

  /* Speaks and shows text. Uses the natural voice, falls back to the browser's */
  const sayAloud = async (text: string) => {
    const parts = speechChunks(text);

    window.clearInterval(revealRef.current);
    setShown("");

    if (neuralRef.current) {
      const result = await speakNeural(text, (segment, index, ms) => {
        revealSegment(parts.slice(0, index).join(" "), segment, ms);
      });

      if (!result.ok) {
        neuralRef.current = false;
        setVoiceKind("browser");

        await speakWithBrowserVoice(
          parts.slice(0, result.spoken).join(" "),
          parts.slice(result.spoken).join(" "),
        );
      }
    } else {
      await speakWithBrowserVoice("", text);
    }

    window.clearInterval(revealRef.current);
    setShown(text);
  };

  /* A short spoken line with no caption, e.g. "Thank you." */
  const sayQuick = async (text: string) => {
    if (neuralRef.current) {
      const result = await speakNeural(text);

      if (result.ok) return;

      neuralRef.current = false;
      setVoiceKind("browser");
    }

    if (support.speak) await speak(text, voiceRef.current);
  };

  /* ----------------------------- Listening ----------------------------- */

  const listen = (): Promise<ListenResult | null> =>
    new Promise((resolve) => {
      const stream = micRef.current;

      if (!stream) {
        resolve(null);
        return;
      }

      go("listening");
      setTranscript("");
      setHeard("");
      setSpoken(false);
      spokenRef.current = false;
      setSilenceLeft(null);
      setLevel(0);

      const listener = new AnswerListener({
        stream,
        lang: "en-IN",
        silenceMs: SILENCE_MS,
        noSpeechMs: NO_SPEECH_MS,
        maxMs: MAX_ANSWER_MS,
        onTranscript: (text) => {
          setTranscript(text);

          if (text && !spokenRef.current) {
            spokenRef.current = true;
            setSpoken(true);
          }
        },
        onLevel: (value) => {
          setLevel(value);

          if (value > 0.15 && !spokenRef.current) {
            spokenRef.current = true;
            setSpoken(true);
          }
        },
        onSilence: setSilenceLeft,
        onDone: (result) => {
          listenerRef.current = null;
          setLevel(0);
          setSilenceLeft(null);
          resolve(result);
        },
      });

      listenerRef.current = listener;

      // A moment of quiet so ELYSIAN's last word is not picked up
      window.setTimeout(() => {
        if (listenerRef.current === listener) listener.start();
      }, 350);
    });

  const waitForTyped = (): Promise<string> =>
    new Promise((resolve) => {
      go("typing");
      setTypedText("");
      setHeard("");
      typedResolveRef.current = resolve;
    });

  /* ----------------------------- Ending ----------------------------- */

  const releaseMedia = () => {
    micRef.current?.getTracks().forEach((track) => track.stop());
    liveCamera?.getTracks().forEach((track) => track.stop());
    screen?.getTracks().forEach((track) => track.stop());
  };

  const closeViva = async (kind: "done" | "time" | "early") => {
    if (finishedRef.current) return;

    finishedRef.current = true;

    listenerRef.current?.discard();
    listenerRef.current = null;
    typedResolveRef.current = null;
    stopSpeaking();

    go("ending");
    setTranscript("");
    setSilenceLeft(null);
    setTimerOn(false);

    const outro =
      kind === "done"
        ? `Thank you, ${firstName}. That was the last question. Your answers have been recorded, and your teacher will review them. I wish you the very best. Goodbye.`
        : kind === "time"
          ? `We have run out of time, so I will close the viva here. Thank you, ${firstName}. Your answers so far have been recorded. Goodbye.`
          : `Alright, ${firstName}. I will close the viva now. Your answers so far have been recorded. Goodbye.`;

    const sessionId = sessionRef.current?.session_id;

    const saving = sessionId
      ? api.session.finish(sessionId).catch((err: unknown) => {
          setToast(messageOf(err));
        })
      : Promise.resolve();

    await Promise.all([sayAloud(outro), saving]);

    releaseMedia();

    if (aliveRef.current) go("ended");
  };

  /* ----------------------------- The conversation ----------------------------- */

  const runQuestions = async (first: SessionQuestion) => {
    let current: SessionQuestion | null = first;
    let lead = "";

    while (current && aliveRef.current && !finishedRef.current) {
      const asking: SessionQuestion = current;

      questionRef.current = asking;
      setQuestion(asking);
      setTopics((list) =>
        list.includes(asking.topic) ? list : [...list, asking.topic],
      );

      go("speaking");
      await sayAloud(lead ? `${lead} ${asking.text}` : asking.text);

      if (!aliveRef.current || finishedRef.current) return;

      // 1. The student answers (by voice, or typed as a fallback)
      let text = "";
      let audio: Blob | null = null;
      let speechSeconds: number | undefined;
      let byVoice = false;

      if (typedRef.current || !micRef.current) {
        text = await waitForTyped();
      } else {
        const result = await listen();

        if (!result) return;

        if (result.reason === "repeat") {
          lead = "";
          continue; // ask the same question again
        }

        text = result.transcript;
        audio = result.audio;
        speechSeconds = result.speechSeconds || undefined;
        byVoice = true;
      }

      if (!aliveRef.current || finishedRef.current) return;

      // 2. Send it to the agents while ELYSIAN acknowledges it
      go("thinking");
      setTranscript("");

      const sessionId = sessionRef.current?.session_id;

      if (!sessionId) return;

      const captions = text.trim();
      const hasAudio = byVoice && !!audio && audio.size > 1000;
      const nothing = byVoice ? !hasAudio && !captions : !captions;

      let response: AnswerResult;

      try {
        const request = hasAudio
          ? api.session.answerVoice(
              sessionId,
              asking.id,
              audio,
              captions,
              speechSeconds,
            )
          : api.session.answer(
              sessionId,
              asking.id,
              captions || "No answer given.",
              { speechSeconds, mode: byVoice ? "voice" : "text" },
            );

        [, response] = await Promise.all([
          sayQuick(nothing ? NO_ANSWER_LINE : pick(ACKS)),
          request,
        ]);
      } catch (err) {
        setToast(messageOf(err));
        await closeViva("early");
        return;
      }

      setAnswered((count) => count + 1);
      setHeard(response.heard);

      // The recording could not be understood by any engine
      if (
        hasAudio &&
        audio &&
        audio.size > 20000 &&
        !response.heard.trim()
      ) {
        setToast(
          "I could not understand that recording, so I will switch to typed answers for the rest of the viva.",
        );
        setTyped(true);
      }

      if (response.finished || !response.question) {
        await closeViva("done");
        return;
      }

      current = response.question;
      lead = response.transition;
    }
  };

  /* Begin: unlock sound, open the mic, then ELYSIAN introduces herself */
  const begin = async () => {
    if (!session || startedRef.current) return;

    startedRef.current = true;
    unlockSpeech();

    if (neuralRef.current) prefetchSpeech([...ACKS, NO_ANSWER_LINE]);

    if (support.record) {
      try {
        micRef.current = await getMicStream();
      } catch {
        setToast(
          "I could not open your microphone, so you can type your answers instead.",
        );
        setTyped(true);
      }
    }

    setSeconds(session.duration_minutes * 60);
    setTimerOn(true);
    go("speaking");

    const teacherLine = session.teacher_name
      ? `${session.teacher_name} has asked me to conduct this viva. `
      : "";

    const intro =
      `Good day, ${firstName}. I am ELYSIAN, your AI viva examiner. ${teacherLine}` +
      `Today's viva is on ${session.subject}. It will last about ${session.duration_minutes} minutes, ` +
      `and I will ask you around ${session.total_questions} questions. ` +
      `Please answer out loud, in your own words. When you have finished, simply pause, and I will move on. ` +
      `Your answers will be recorded. Shall we begin?`;

    await sayAloud(intro);

    if (!aliveRef.current || finishedRef.current) return;

    await runQuestions(session.question);
  };

  /* ----------------------------- Effects ----------------------------- */

  // Start (or resume) the session on the server
  useEffect(() => {
    aliveRef.current = true;

    const vivaId = Number(sessionStorage.getItem(VIVA_KEY));

    if (!Number.isInteger(vivaId) || vivaId <= 0) {
      setError("No viva was selected. Please start it from your dashboard.");
      return;
    }

    let cancelled = false;

    api.session
      .start(vivaId)
      .then((data) => {
        if (cancelled) return;

        sessionRef.current = data;
        setSession(data);
        setTopics([data.question.topic]);
        setSeconds(data.duration_minutes * 60);
        setAnswered(data.question.number - 1);
        go("ready");
      })
      .catch((err: unknown) => {
        if (!cancelled) setError(messageOf(err));
      });

    // Which voice and listening engines does the server offer?
    api
      .voiceStatus()
      .then((status) => {
        if (cancelled) return;

        const neural = status.speaking.engines.some(
          (engine) => engine === "edge" || engine === "groq",
        );
        const serverListens = status.listening.engines.some(
          (engine) => engine === "groq" || engine === "local",
        );

        neuralRef.current = neural;
        setVoiceKind(neural ? "neural" : "browser");

        if (!serverListens && !support.captions) {
          setTyped(true);
        }
      })
      .catch(() => {
        neuralRef.current = false;
        setVoiceKind("browser");
      });

    return () => {
      cancelled = true;
      aliveRef.current = false;
      window.clearInterval(revealRef.current);
      stopSpeaking();
      listenerRef.current?.discard();
      micRef.current?.getTracks().forEach((track) => track.stop());
    };
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, []);

  // Browser voices (used only as a backup)
  useEffect(() => {
    if (!support.speak) return;

    void loadVoices().then((all) => {
      const english = all.filter((voice) =>
        voice.lang.toLowerCase().startsWith("en"),
      );
      const chosen = pickVoice(all);

      voiceRef.current = chosen;
      setVoices(english.length > 0 ? english : all);
      setVoiceName(chosen?.name ?? "");
    });
  }, [support.speak]);

  // A working camera: reuse the one from the camera check if it is still live,
  // otherwise open a fresh one (the old stream is often stopped by then)
  useEffect(() => {
    let cancelled = false;

    const stillLive = storedCamera
      ?.getVideoTracks()
      .some((track) => track.readyState === "live");

    if (storedCamera && stillLive) {
      setLiveCamera(storedCamera);
      setCameraFailed(false);
      return;
    }

    navigator.mediaDevices
      .getUserMedia({ video: true })
      .then((stream) => {
        if (cancelled) {
          stream.getTracks().forEach((track) => track.stop());
          return;
        }

        setLiveCamera(stream);
        setCameraFailed(false);
        useViva.getState().set({ camera: stream });
      })
      .catch(() => {
        if (!cancelled) setCameraFailed(true);
      });

    return () => {
      cancelled = true;
    };
  }, [storedCamera, cameraTick]);

  // Show the camera in the preview
  useEffect(() => {
    const video = videoRef.current;

    if (video && liveCamera) {
      video.srcObject = liveCamera;
      void video.play().catch(() => undefined);
    }
  }, [liveCamera, phase]);

  // Countdown
  useEffect(() => {
    if (!timerOn) return;

    const id = window.setInterval(() => {
      setSeconds((current) => Math.max(0, current - 1));
    }, 1000);

    return () => window.clearInterval(id);
  }, [timerOn]);

  useEffect(() => {
    if (timerOn && seconds === 0) void closeViva("time");
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [timerOn, seconds]);

  // Proctoring
  const watching = !!session && phase !== "ended" && phase !== "loading";

  useEffect(() => {
    if (!watching || !session) return;

    const send = (type: string) => {
      void api.session.event(session.session_id, type).catch(() => undefined);
    };

    const onVisibility = () => {
      if (document.hidden) {
        send("tab_hidden");
        setToast("Please stay on this tab.");
      }
    };

    const onBlur = () => send("window_blur");

    const onBeforeUnload = (event: BeforeUnloadEvent) => {
      event.preventDefault();
      event.returnValue = "";
    };

    document.addEventListener("visibilitychange", onVisibility);
    window.addEventListener("blur", onBlur);
    window.addEventListener("beforeunload", onBeforeUnload);

    return () => {
      document.removeEventListener("visibilitychange", onVisibility);
      window.removeEventListener("blur", onBlur);
      window.removeEventListener("beforeunload", onBeforeUnload);
    };
  }, [watching, session]);

  // Screen sharing stopped by the student
  useEffect(() => {
    if (!screen || !session) return;

    const track = screen.getVideoTracks()[0];

    if (!track) return;

    track.onended = () => {
      void api.session
        .event(session.session_id, "screen_share_stopped")
        .catch(() => undefined);
      setToast("Screen sharing stopped. Your viva has been submitted.");
      void closeViva("early");
    };

    return () => {
      track.onended = null;
    };
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [screen, session]);

  /* ----------------------------- Buttons ----------------------------- */

  const doneAnswering = () => listenerRef.current?.stop("manual");

  const repeatQuestion = () => {
    if (phaseRef.current === "listening") {
      listenerRef.current?.stop("repeat");
    } else if (phaseRef.current === "typing" && questionRef.current) {
      void sayQuick(questionRef.current.text);
    }
  };

  const submitTyped = () => {
    const resolve = typedResolveRef.current;

    if (!resolve || !typedText.trim()) return;

    typedResolveRef.current = null;
    resolve(typedText.trim());
  };

  const switchToTyping = () => {
    setTyped(true);

    if (phaseRef.current === "listening") listenerRef.current?.stop("repeat");
  };

  const changeVoice = (name: string) => {
    setVoiceName(name);
    voiceRef.current = voices.find((voice) => voice.name === name) ?? null;

    if (!neuralRef.current && support.speak) {
      void speak("Hello, this is how I sound.", voiceRef.current);
    }
  };

  /* ----------------------------- Screens ----------------------------- */

  if (error) {
    return (
      <main className="complete">
        <Logo />

        <section>
          <h1>We could not start your viva</h1>
          <p>{error}</p>

          <button type="button" className="pill" onClick={backToDashboard}>
            Back to dashboard
          </button>
        </section>
      </main>
    );
  }

  if (phase === "ended") {
    return (
      <main className="complete">
        <Logo />

        <section>
          <div className="checkmark">✓</div>

          <h1>Thank you, your viva is complete</h1>

          <p>
            You answered {answered} {answered === 1 ? "question" : "questions"}.
          </p>

          <p className="muted">
            Your spoken answers were recorded. Your teacher will review them,
            and you can see your result in your history.
          </p>

          <button type="button" className="pill" onClick={backToDashboard}>
            Back to dashboard
          </button>
        </section>
      </main>
    );
  }

  const minutes = String(Math.floor(seconds / 60)).padStart(2, "0");
  const secondsPart = String(seconds % 60).padStart(2, "0");

  const orbState =
    phase === "speaking"
      ? "speaking"
      : phase === "listening"
        ? "listening"
        : phase === "thinking" || phase === "ending"
          ? "thinking"
          : "idle";

  const total = session?.total_questions ?? 0;
  const progress = total ? Math.min(100, (answered / total) * 100) : 0;
  const turnClass =
    phase === "listening" || phase === "typing" ? "candidate" : "examiner";

  const questionText =
    shown ||
    (phase === "loading"
      ? "Getting your viva ready…"
      : "Whenever you are ready.");

  const showTyping = phase === "typing" || (typed && phase !== "listening");

  return (
    <main className="interview">
      <header>
        <div>
          <Logo />

          <small className="recording">
            <i /> Recording · {session?.subject ?? "Viva"}
          </small>
        </div>

        <div className="timer">
          <Clock3 />
          {minutes}:{secondsPart}
        </div>
      </header>

      <nav className="tabs">
        {(topics.length > 0 ? topics : [session?.subject ?? "Viva"]).map(
          (topic) => (
            <div
              className={topic === question?.topic ? "selected" : ""}
              key={topic}
            >
              {topic}
              <i />
            </div>
          ),
        )}
      </nav>

      <section className="question-area">
        <div
          className={`orb ${orbState}`}
          style={{ "--level": level } as CSSProperties}
        >
          <div>
            <Logo />
          </div>
        </div>

        <div className="question">
          <small>ELYSIAN · AI EXAMINER</small>

          <p
            className={`question-text ${questionText.length > 200 ? "long" : ""}`}
            aria-live="polite"
          >
            {questionText}
          </p>

          <div className="answer-bar">
            <i style={{ width: `${progress}%` }} />
          </div>

          <div className="stepper" aria-label="Progress">
            {Array.from({ length: total }, (_, index) => (
              <span
                key={index}
                className={`step-dot ${
                  index < answered
                    ? "done"
                    : index === answered
                      ? "current"
                      : ""
                }`}
              >
                {index + 1}
              </span>
            ))}

            <small>
              {session && question && phase !== "ready"
                ? `Question ${question.number} of ${question.total}`
                : "Your voice viva with ELYSIAN"}
            </small>
          </div>
        </div>
      </section>

      <section className="answer-layout">
        <div className="self-preview">
          <div className="preview">
            {liveCamera ? (
              <video ref={videoRef} autoPlay muted playsInline />
            ) : (
              <span className="camera-note">
                {cameraFailed
                  ? "Camera unavailable. Allow camera access, then retry."
                  : "Starting camera…"}
              </span>
            )}
          </div>

          {cameraFailed && (
            <button
              type="button"
              className="dashboard-secondary compact"
              onClick={() => setCameraTick((tick) => tick + 1)}
            >
              Retry camera
            </button>
          )}

          <small className="candidate-label">
            Candidate · {getUser()?.name ?? firstName}
          </small>
        </div>

        <div className="answer-box">
          <div className="answer-title">
            Your answer
            <span className={`turn-badge ${turnClass}`}>{TURN[phase]}</span>
          </div>

          {showTyping ? (
            <>
              <textarea
                value={typedText}
                onChange={(event) => setTypedText(event.target.value)}
                placeholder="Type your answer here..."
                disabled={phase !== "typing"}
              />

              <button
                type="button"
                className="pill"
                disabled={phase !== "typing" || !typedText.trim()}
                onClick={submitTyped}
              >
                Submit answer
              </button>
            </>
          ) : (
            <div className="voice-panel">
              <div className="voice-level" aria-hidden="true">
                {Array.from({ length: 18 }, (_, index) => (
                  <i
                    key={index}
                    style={{
                      height: `${
                        6 +
                        Math.min(
                          1,
                          level * (0.55 + 0.45 * ((index % 5) / 4)),
                        ) *
                          32
                      }px`,
                    }}
                  />
                ))}
              </div>

              <p className="voice-transcript">
                {phase === "listening"
                  ? transcript ||
                    (spoken
                      ? "Recording your answer…"
                      : "Start speaking whenever you are ready…")
                  : phase === "speaking"
                    ? "Listen to the question, then answer out loud."
                    : phase === "thinking"
                      ? "Thank you. One moment…"
                      : ""}
              </p>

              {phase === "listening" && silenceLeft !== null && (
                <div className="silence-note" role="status">
                  <div className="silence-bar">
                    <i
                      style={{
                        width: `${Math.max(
                          0,
                          Math.min(100, (silenceLeft / SILENCE_MS) * 100),
                        )}%`,
                      }}
                    />
                  </div>
                  Finishing your answer in {Math.ceil(silenceLeft / 1000)}s.
                  Keep speaking to continue.
                </div>
              )}

              {phase === "listening" && (
                <button
                  type="button"
                  className="pill"
                  onClick={doneAnswering}
                  disabled={!spoken}
                >
                  <Mic size={18} /> I'm done answering
                </button>
              )}
            </div>
          )}

          {heard && phase !== "listening" && (
            <p className="heard-box">
              <strong>What I heard:</strong> “{heard}”
            </p>
          )}

          <div className="actions">
            <button type="button" onClick={repeatQuestion}>
              <Repeat2 /> Repeat question
            </button>

            {!typed && support.record && (
              <button type="button" onClick={switchToTyping}>
                Type instead
              </button>
            )}

            <button
              type="button"
              className="end"
              onClick={() => {
                if (
                  window.confirm(
                    "End this viva now? Only the questions you answered will be saved.",
                  )
                ) {
                  void closeViva("early");
                }
              }}
            >
              <PhoneOff /> End interview
            </button>
          </div>

          <div className="voice-footer">
            <span className="voice-kind">
              ELYSIAN's voice:{" "}
              {voiceKind === "neural" ? "natural (server)" : "browser voice"}
            </span>

            {voiceKind === "browser" && voices.length > 1 && (
              <label className="voice-picker">
                Voice
                <select
                  value={voiceName}
                  onChange={(event) => changeVoice(event.target.value)}
                >
                  {voices.map((voice) => (
                    <option key={voice.name} value={voice.name}>
                      {voice.name}
                    </option>
                  ))}
                </select>
              </label>
            )}
          </div>
        </div>
      </section>

      {phase === "ready" && session && (
        <div className="voice-start-overlay">
          <div className="voice-start-card">
            <h2>Ready to begin, {firstName}?</h2>

            <p>
              ELYSIAN will introduce herself and ask you questions out loud.
              Answer by speaking, then pause when you are finished.
            </p>

            <ul>
              <li>Find a quiet place, and use headphones if you can.</li>
              <li>Speak clearly and in your own words.</li>
              <li>
                A pause of a few seconds means you have finished your answer.
              </li>
              <li>
                Your voice answers are recorded for your teacher to review.
              </li>
            </ul>

            {!support.record && (
              <p className="voice-warning">
                This browser cannot record audio. Please use Chrome or Edge
                for the voice viva. You can still answer by typing.
              </p>
            )}

            <button
              type="button"
              className="pill"
              onClick={() => void begin()}
            >
              Begin viva
            </button>
          </div>
        </div>
      )}

      {toast && (
        <div className="toast">
          {toast}

          <button type="button" onClick={() => setToast("")}>
            ×
          </button>
        </div>
      )}
    </main>
  );
}
