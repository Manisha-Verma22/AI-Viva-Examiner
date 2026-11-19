"""Fallback questions used when the AI is not available.
Each entry: (topic, difficulty, question). Topics match knowledge.SYLLABUS."""

BANK: dict[str, list[tuple[str, str, str]]] = {
    "data structures": [
        ("Stacks and queues", "easy", "What is the difference between a stack and a queue, and when would you choose each?"),
        ("Stacks and queues", "hard", "How would you implement a queue using two stacks, and what is the amortised cost?"),
        ("Linked lists", "easy", "Compare an array and a linked list for insertion and access."),
        ("Linked lists", "medium", "How would you detect a cycle in a singly linked list?"),
        ("Trees and BSTs", "medium", "Explain how a balanced binary search tree improves lookup time."),
        ("Trees and BSTs", "hard", "What happens to a BST's performance when keys arrive in sorted order, and how do AVL or red-black trees fix it?"),
        ("Hashing", "medium", "When would you use a hash table instead of an array, and what are its risks?"),
        ("Hashing", "hard", "Compare chaining and open addressing for resolving hash collisions."),
        ("Heaps and priority queues", "medium", "How does a heap support a priority queue, and what is the cost of insert and extract?"),
    ],
    "dbms": [
        ("Normalisation", "easy", "What does normalisation achieve in a relational database?"),
        ("Normalisation", "medium", "Explain the difference between 2NF and 3NF with a small example."),
        ("Transactions and ACID", "easy", "Explain the ACID properties of a transaction."),
        ("Transactions and ACID", "hard", "Why can two concurrent transactions produce a wrong result, and how do isolation levels help?"),
        ("Indexing", "medium", "How does indexing speed up queries, and what does it cost?"),
        ("Indexing", "hard", "When can an index make a query slower, and how would you decide which columns to index?"),
        ("Keys and constraints", "easy", "What is the difference between a primary key and a foreign key?"),
        ("Concurrency control", "hard", "Compare locking and timestamp ordering for concurrency control."),
    ],
    "operating systems": [
        ("Processes and threads", "easy", "What is the difference between a process and a thread?"),
        ("Processes and threads", "medium", "What happens during a context switch, and why is it costly?"),
        ("CPU scheduling", "medium", "Compare two CPU scheduling algorithms and say when each is a good choice."),
        ("Deadlocks", "medium", "Explain how a deadlock can occur and one way to prevent it."),
        ("Deadlocks", "hard", "State the four Coffman conditions and explain which one is easiest to break in practice."),
        ("Memory management", "medium", "How does virtual memory work, and why is it useful?"),
        ("Memory management", "hard", "What is thrashing, and how can an operating system reduce it?"),
        ("Synchronisation", "medium", "What is a semaphore and when would you use one instead of a mutex?"),
    ],
    "computer networks": [
        ("TCP and UDP", "easy", "What is the difference between TCP and UDP?"),
        ("TCP and UDP", "hard", "How do TCP congestion control and flow control differ?"),
        ("OSI and TCP/IP layers", "medium", "Describe the layers of the TCP/IP model and give one protocol in each."),
        ("DNS and HTTP", "easy", "What is the role of DNS?"),
        ("DNS and HTTP", "medium", "Explain what happens when you type a URL into a browser."),
        ("Routing and switching", "medium", "What is the difference between a switch and a router?"),
        ("Reliable delivery", "hard", "How does TCP provide reliable delivery over an unreliable network?"),
    ],
    "algorithms": [
        ("Complexity analysis", "easy", "What is time complexity, and why does it matter?"),
        ("Complexity analysis", "medium", "Explain the difference between best, average and worst case with an example."),
        ("Sorting", "medium", "Compare quicksort and merge sort."),
        ("Sorting", "hard", "Why is comparison-based sorting limited to O(n log n), and how can counting sort beat it?"),
        ("Dynamic programming", "medium", "Explain the idea behind dynamic programming with an example."),
        ("Graph traversal", "medium", "Explain breadth-first search and where you would use it."),
        ("Greedy algorithms", "hard", "What is a greedy algorithm, and give an example where greedy fails."),
    ],
}

GENERIC = {
    "easy": "In your own words, what is the main idea of {topic} in {subject}?",
    "medium": "Describe {topic} in {subject} and give a short example of how it is used.",
    "hard": "What trade-offs, limits or edge cases should you consider with {topic} in {subject}?",
}


def bank_for(subject: str) -> list[tuple[str, str, str]]:
    key = subject.strip().lower()

    for name, entries in BANK.items():
        if name in key or key in name:
            return entries

    return []
