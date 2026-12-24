import json
import re
from difflib import SequenceMatcher
from datetime import datetime
from typing import Any, Dict, Optional, List, Tuple

from .command_values import (
    WAKE_RE, When, mentions_money, normalize, parse_amount, parse_when, strip_lead, words_to_digits,
)

try:
    from sklearn.feature_extraction.text import TfidfVectorizer
    from sklearn.linear_model import LogisticRegression
    SKLEARN_AVAILABLE = True
except Exception:
    TfidfVectorizer = None
    LogisticRegression = None
    SKLEARN_AVAILABLE = False

# The only actions an LLM reply can lead to. It can never delete, open files, type or click.
LLM_INTENTS = frozenset({
    "create_task", "add_reminder", "add_expense", "add_income", "open_app", "list_tasks",
    "check_balance", "time_query", "greeting", "help", "chitchat", "unknown",
})

ADD = r"(?:add|create|make|new|set|put|log|record)\s+(?:(?:an?|the|my|new|another)\s+)*"
TASK_LEAD_RE = re.compile(rf"^(?:{ADD}(?:task|to ?do|vela)\b(?: list)?|new task\b|task add\b|add to (?:my|the) (?:to ?do )?list\b)")
REMIND_RE = re.compile(
    rf"(?:\b{ADD})?\b(?:reminder|alarm)\b(?: put\b)?|\bremind(?: me)?\b|\b(?:ping|alert|notify) me\b"
    r"|\bwake me(?: up)?(?: with an alarm)?\b"
)
_PERIOD = r"(?:day|week|month|year|hour|minute|morning|afternoon|evening|night|weekday|weekend|(?:mon|tues|wednes|thurs|fri|satur|sun)day)"
REPEAT_RE = re.compile(rf"\b(?:every|each)\s*(?:single |other |\d+ )?{_PERIOD}s?\b|\b(?:daily|weekly|monthly|hourly)(?= at\b|$)")

# A sentence about money that the user has not spent
NOT_SPENT_RE = re.compile(
    r"\b(?:\w+n't|dont|didnt|havent|wont|not|never|without|instead|tomorrow|next|need|want|(?:is|are|was) (?:rs |inr |[$₹] ?)?\d+|will|would|should|might|going to|plan|if|owes?|costs|"
    r"tasks?|to ?do)\b|^(?:show|list|display|find|tell|how|what)\b"
)
OWN_PAYMENT_RE = re.compile(
    r"(?:^|\b(?:today|yesterday|and|then|i|we|i've|we've|i have|we have) )(?:just |also |only |already )*(?:spent|spend|paid|bought)\b"
)

EXPENSE_HINTS = (
    "food", "lunch", "dinner", "coffee", "tea", "restaurant", "transport", "uber", "taxi",
    "bus", "train", "auto", "petrol", "fuel", "shopping", "grocery", "groceries", "medicine", "doctor",
    "rent", "recharge", "bill", "internet", "electricity", "movie",
)
EXPENSE_CATEGORIES = {
    "food": ("food", "lunch", "dinner", "burger", "coffee", "restaurant", "sapadu"),
    "transport": ("uber", "taxi", "bus", "train", "auto", "petrol"),
    "shopping": ("amazon", "clothes", "shopping", "gift"),
    "health": ("medicine", "doctor", "gym", "health"),
}
EFFORT_WORDS = (
    "finish", "code", "build", "study", "prepare", "debug", "write", "work", "assignment", "report",
    "create", "creating", "design", "make", "update", "ui", "dashboard",
)


def has_word(text: str, *words: str) -> bool:
    return bool(re.search(rf"\b(?:{'|'.join(words)})s?\b", text))


class NLPParser:
    """
    Advanced Conversational NLU for M.I.L.O.
    Uses Local Llama 3 to semantically understand intent and extract entities.
    """
    
    def __init__(self):
        print("🧠 Initializing Conversational NLP (Llama 3)...")

        self.llm = None
        self._llm_disabled = False
        self._app_catalog: List[str] = [
            "notepad", "calculator", "paint", "word", "excel", "powerpoint",
            "chrome", "firefox", "edge", "brave", "opera", "browser",
            "code", "vscode", "visual studio", "terminal", "cmd", "powershell",
            "slack", "discord", "spotify", "file explorer", "settings"
        ]
        self._app_aliases: Dict[str, str] = {
            "note pad": "notepad",
            "not pad": "notepad",
            "notebad": "notepad",
            "not bad": "notepad",
            "north bad": "notepad",
            "noth bad": "notepad",
            "noths bad": "notepad",
            "north pad": "notepad",
            "open note": "notepad",
            "vs code": "vscode",
            "visual studio code": "vscode",
            "ms word": "word",
            "power point": "powerpoint",
            "google chrome": "chrome",
            "microsoft edge": "edge"
        }
        self._init_llm()
        self._init_intent_classifier()

    def _init_intent_classifier(self):
        """Initialize a lightweight local intent classifier as a defensive fallback."""
        self._intent_vectorizer = None
        self._intent_clf = None
        if not SKLEARN_AVAILABLE:
            return

        samples: List[Tuple[str, str]] = [
            ("add task to finish report tomorrow", "create_task"),
            ("create a task for interview", "create_task"),
            ("put this on my list", "create_task"),
            ("show my tasks", "list_tasks"),
            ("list pending tasks", "list_tasks"),
            ("add expense 500 for food", "add_expense"),
            ("for food add a 50", "add_expense"),
            ("log kharcha 120", "add_expense"),
            ("add income 2500", "add_income"),
            ("check my balance", "check_balance"),
            ("what is my balance", "check_balance"),
            ("remind me in 10 minutes", "add_reminder"),
            ("set reminder at 5 pm", "add_reminder"),
            ("open brave browser", "open_app"),
            ("launch notepad", "open_app"),
            ("hello milo", "greeting"),
            ("help me", "help"),
            ("what time is it", "time_query"),
        ]

        try:
            texts = [s[0] for s in samples]
            labels = [s[1] for s in samples]
            self._intent_vectorizer = TfidfVectorizer(ngram_range=(1, 2), min_df=1)
            X = self._intent_vectorizer.fit_transform(texts)
            self._intent_clf = LogisticRegression(max_iter=500, class_weight="balanced")
            self._intent_clf.fit(X, labels)
        except Exception:
            self._intent_vectorizer = None
            self._intent_clf = None

    def _predict_intent_local(self, text_lower: str) -> Tuple[Optional[str], float]:
        if not self._intent_vectorizer or not self._intent_clf:
            return None, 0.0
        try:
            X = self._intent_vectorizer.transform([text_lower])
            probs = self._intent_clf.predict_proba(X)[0]
            idx = int(probs.argmax())
            return self._intent_clf.classes_[idx], float(probs[idx])
        except Exception:
            return None, 0.0

    def _init_llm(self):
        try:
            from langchain_ollama import OllamaLLM
            try:
                self.llm = OllamaLLM(model="llama3", format="json", temperature=0.0)
            except TypeError:
                self.llm = OllamaLLM(model="llama3", temperature=0.0)
            return
        except Exception:
            pass

        try:
            from langchain_community.llms import Ollama
            self.llm = Ollama(model="llama3", format="json", temperature=0.0)
        except Exception:
            self.llm = None
        
    def _get_system_prompt(self) -> str:
        """The strict instruction set for the LLM."""
        current_time = datetime.now().strftime('%Y-%m-%d %H:%M:%S')
        
        return f"""
        You are the Intent Routing Engine for M.I.L.O., a context-aware assistant.
        Strictly categorize requests as either a TASK or a REMINDER based on the psychological difference between Effort and Time.

        1. THE TASK (Effort-Based):
           - Purpose: Actions requiring focus, sustained effort, or multi-step work.
           - Triggers: "finish", "build", "study", "code", "prepare", "write", "debug", "start".
           - Lifecycle: Something that sits on a list until "Done".
           - Output Intent: "create_task"

        2. THE REMINDER (Time-Based Alarm):
           - Purpose: Low-effort, instantaneous triggers or memory cues.
           - Triggers: "remind me", "ping me", "alert me", "notify me", "alarm".
           - Exactness: Relies strictly on an exact time or countdown.
           - Output Intent: "add_reminder"

        3. OTHER INTENTS:
           - "add_expense": If currency ($, rupees, bucks) or "spent/cost" is mentioned.
           - "open_app": If user wants to launch software (browser, code, etc).
           - "list_tasks": If user wants to see their current workload.
           - "greeting": Casual hellos.
           - "chitchat": Anything else, including questions and general conversation.

        Current system time: {current_time}
        You MUST respond ONLY with a valid JSON object.
        
        Task Example: {{"intent": "create_task", "entities": {{"title": "Code dashboard UI", "priority": "high", "date": "2026-03-05 09:00:00"}}}}
        Reminder Example: {{"intent": "add_reminder", "entities": {{"title": "Call Mom", "date": "18:00:00"}}}}
        """

    def parse(self, text: str) -> dict:
        """Parse a command with the local rules, and ask the LLM only when they do not recognise it."""
        if not text:
            return {"intent": "unknown", "entities": {}, "original_text": text, "confidence": 0.0}

        print(f"[NLP] Parsing: '{text}'")  # Debug log
        result = self._fallback_parse(text)
        if result["intent"] == "chitchat" and self.llm is not None and not self._llm_disabled:
            result = self._ask_llm(text) or result
        print(f"[NLP] Result - Intent: {result['intent']}, Confidence: {result['confidence']}")
        return result

    def _ask_llm(self, text: str) -> Optional[Dict[str, Any]]:
        """Return the LLM's reading of the text, or None when its reply cannot be used.

        The LLM only chooses the kind of action and the wording of a title. Amounts, times and
        app names always come from the user's own words.
        """
        try:
            response = self.llm.invoke(f"{self._get_system_prompt()}\n\nUser: \"{text}\"\nOutput:")
        except Exception as e:
            self._llm_disabled = True
            print(f"⚠️ Ollama unavailable, switching to offline NLP fallback: {e}")
            return None

        try:
            data = json.loads(response)
        except (TypeError, ValueError):
            return None
        if not isinstance(data, dict):
            return None
        intent, entities = data.get("intent"), data.get("entities")
        if not isinstance(intent, str) or intent not in LLM_INTENTS or not isinstance(entities, dict):
            return None

        t = self._normalize_text(text)
        title = entities.get("title")
        title = title.strip()[:200] if isinstance(title, str) else ""
        if intent == "create_task":
            return self._task(text, t, title)
        if intent == "add_reminder":
            return self._reminder(text, t, title)
        if intent in ("add_expense", "add_income"):
            # The rules did not see a payment here, so the user has to say it plainly.
            word = "expense" if intent == "add_expense" else "income"
            return self._result(text, intent, 0.9, clarification_prompt=(
                f"If you want to save an {word}, please say the amount like this: 'add {word} 500'."))
        if intent == "open_app":
            app_name = self._find_app(t)
            return self._result(text, "open_app", 0.9, app_name=app_name) if app_name else None
        return self._result(text, intent, 0.9)

    @staticmethod
    def _result(raw_text: str, intent: str, confidence: float, **entities) -> Dict[str, Any]:
        return {"intent": intent, "entities": entities, "original_text": raw_text, "confidence": confidence}

    def _normalize_text(self, text: str) -> str:
        """Normalize text for matching, without changing amounts and times"""
        t = normalize(strip_lead(text))
        # Speech-to-text corrections
        t = re.sub(r"\b(?:wapan|warp)\b", "open", t)
        t = re.sub(r"\b(add|create|new) (a )?toss\b", r"\1 task", t)
        t = re.sub(r"^had it asked\b", "add task", t)
        t = re.sub(r"^i ask for\b", "add task for", t)
        t = re.sub(r"\b(for|on) foot\b", r"\1 food", t)
        t = re.sub(r"\b(?:power|our) point\b", "powerpoint", t)
        return re.sub(r"\b(next|previous) (?:later|layer)\b", r"\1 slide", t)

    def _app_similarity(self, left: str, right: str) -> float:
        return SequenceMatcher(None, left, right).ratio()

    def _generate_ngrams(self, words: List[str], max_n: int = 3) -> List[str]:
        phrases: List[str] = []
        if not words:
            return phrases
        max_size = min(max_n, len(words))
        for size in range(1, max_size + 1):
            for index in range(0, len(words) - size + 1):
                phrases.append(" ".join(words[index:index + size]))
        return phrases

    def _find_app(self, phrase: str) -> Optional[str]:
        """Return the app named in the phrase as whole words, preferring the longest name."""
        names = {**{app: app for app in self._app_catalog}, **self._app_aliases}
        for name in sorted(names, key=len, reverse=True):
            if re.search(rf"\b{re.escape(name)}\b", phrase):
                return names[name]
        return None

    def _extract_open_app_name(self, text_lower: str) -> Optional[str]:
        found = re.search(r"\b(open|launch|start|run|fire up|kholo|pannu)\b\s*(.*)", text_lower)
        if not found:
            return None

        # Keep only the command segment when user says multiple clauses.
        phrase = re.split(r"\b(?:and|then|after that|for me|please)\b", found[2])[0]
        phrase = re.sub(r"^(?:the|my|an?)\s+", "", phrase.strip())
        if not phrase:
            return None
        if found[1] in ("start", "run"):  # 'start code review' is not a request for an app
            return self._app_aliases.get(phrase) or (phrase if phrase in self._app_catalog else None)

        app = self._find_app(phrase)
        if app:
            return app

        best_match: Optional[Tuple[str, float]] = None
        for candidate in self._generate_ngrams(phrase.split(), max_n=3):
            for app in self._app_catalog:
                score = self._app_similarity(candidate, app)
                if best_match is None or score > best_match[1]:
                    best_match = (app, score)
            for alias, app in self._app_aliases.items():
                score = self._app_similarity(candidate, alias)
                if best_match is None or score > best_match[1]:
                    best_match = (app, score)

        if best_match and best_match[1] >= 0.72:
            return best_match[0]
        return None

    def _fallback_parse(self, text: str) -> Dict[str, Any]:
        """Rule-based parsing. Every rule matches whole words, and the first matching rule wins."""
        t = self._normalize_text(text)
        greeted = bool(WAKE_RE.match(text.strip()))
        greeting = re.match(r"(?:hello|hi|hey|yo|vanakkam|namaskaram)\b(?: (?:there|buddy|everyone))?\s*", t)
        if greeting:
            greeted = True
            t = strip_lead(t[greeting.end():])
        if not t:
            return self._result(text, "greeting" if greeted else "unknown", 0.95)

        t = re.sub(r"^(?:do not|don'?t) (?:let me )?forget (?:to |about )?", "", t)
        if re.match(r"(?:i )?(?:don'?t|do not|never)\b", t):
            return self._result(text, "unknown", 0.95)
        if re.match(r"(?:i need |show )?help\b", t):
            return self._result(text, "help", 0.95)

        slide = re.fullmatch(
            r"(?:go |move )?(?:to )?(?:the )?"
            r"(?:(next|advance|adutha)|previous|prev|paya|go back) (?:slide|page)(?: please)?", t)
        if slide:
            return self._result(text, "next_slide" if slide[1] else "prev_slide", 0.98)

        digits = re.sub(r"^task (\d+) (?:is )?(done|completed?|finished)$", r"complete task \1", words_to_digits(t))
        numbered = re.fullmatch(
            r"(?:(delete|remove|cancel|erase)|complete|finish|mark|close) (?:the |my )?task "
            r"(?:number |no )?#?(\d{1,9})(?: (?:as )?(?:done|completed?|finished))?", digits)
        if numbered:
            intent = "delete_task" if numbered[1] else "complete_task"
            return self._result(text, intent, 0.95, task_id=int(numbered[2]))
        if re.match(r"(?:delete|remove|cancel|erase|clear)\b", t):
            return self._result(text, "delete_task" if re.search(r"\btasks?\b", t) else "unknown", 0.9)
        if re.match(r"(?:complete|finish|mark|close) (?:the |my )?tasks?\b", t):
            return self._result(text, "complete_task", 0.9)

        if re.match(r"type\b", t):
            typed_text = t[len("type"):].strip()
            if typed_text:
                return self._result(text, "computer_type", 0.94, text=typed_text)

        if TASK_LEAD_RE.match(t):
            return self._task(text, t)
        if re.match(r"(?:show|list|display|read|tell me|what)\b.*\b(?:tasks?|to ?dos?|to ?do list)\b", t):
            return self._result(text, "list_tasks", 0.9)
        if re.match(r"(?:check|show|display|tell me|what|how much|my|balance)\b.*\bbalance\b|balance\b", t):
            return self._result(text, "check_balance", 0.9)

        money = mentions_money(digits) and not NOT_SPENT_RE.search(digits)
        if re.match(rf"{ADD}(?:income|salary)\b", t):
            return self._money(text, t, "add_income")
        if re.match(rf"{ADD}(?:expenses?|kharcha|selavu|spending)\b|expense add\b", t):
            return self._money(text, t, "add_expense")
        if money and (re.match(r"(?:i |we )?(?:just )?(?:earned|got paid)\b", t)
                      or re.match(r"(?:i |we )?(?:just )?received\b.*(?:\b(?:rupees?|rs|inr|dollars?)\b|[$₹])", t)):
            return self._money(text, t, "add_income")
        if money and re.match(r"(?:i |we )?(?:just )?(?:spent|paid|bought)\b", t):
            return self._money(text, t, "add_expense")

        # Context-aware computer-use intents
        if re.match(r"(?:click|tap)\b", t) and re.search(r"\b(?:on|link|button|text)\b", t):
            target = re.sub(r"\b(?:click|tap|on|the|link|button|text|for|please)\b", " ", t)
            target = re.sub(r"\s+", " ", target).strip()
            if target:
                return self._result(text, "computer_click_text", 0.9, target_text=target)

        search = re.search(r"(?:^|\b(?:and|then) )(?:search|google|find|thedu|sollu)\b(.*)", t)
        if search:
            in_browser = re.search(r"\b(?:for|in (?:browser|chrome|brave|edge|firefox)|here)\b", t)
            query = re.sub(r"\b(?:in (?:browser|chrome|brave|edge|firefox)|here|please)\b", " ", search[1])
            query = re.sub(r"\s+", " ", query).strip()
            query = re.sub(r"^(?:search )?(?:for |about )?", "", query)
            if query:
                on_page = in_browser and re.match(r"(?:search|find)\b", t)
                return self._result(text, "computer_search" if on_page else "google_search", 0.92, query=query)

        question = re.match(
            r"(?:what|how|why|who|when|where|which|is|are|was|were|do|does|did|should|would|will|if)\b", t)
        if re.match(r"(?:open|launch|start|run|fire up|kholo)\b", t) or (
                not question and re.search(r"\b(?:open|launch|kholo|pannu)\b", t)):
            app_name = self._extract_open_app_name(t)
            if app_name:
                return self._result(text, "open_app", 0.95, app_name=app_name)

        if REMIND_RE.search(t) and not re.match(r"(?:show|list|display|what|which|how|why|did|is|are)\b", t):
            return self._reminder(text, t)

        if not question:
            if money and has_word(t, "salary", "credited", "refund", "refunded", "income", "cashback"):
                return self._result(text, "add_income", 0.9, clarification_prompt=(
                    "Is that income? If so, please say the amount like this: 'add income 500'."))
            someone_paid = has_word(t, "spent", "spend", "paid", "bought")
            if money and (OWN_PAYMENT_RE.search(t) if someone_paid else (
                has_word(t, "cost me", "cost us", "expense", "selavu", "kharcha")
                or (re.search(r"\b(?:rupees?|rs|inr|bucks?|dollars?)\b|[$₹]", t) and has_word(t, *EXPENSE_HINTS))
                or (has_word(t, "add", "log", "record", "put", "for") and has_word(t, *EXPENSE_HINTS))
            )):
                return self._money(text, t, "add_expense")
            if re.search(r"\b(?:tasks?|to ?do|vela|(?:my|the) list)\b", t):
                return self._task(text, t)
            if has_word(t, "call", "drink water", "check oven") and self._when(t).status in ("ok", "meridiem"):
                return self._reminder(text, t)
            if has_word(t, *EFFORT_WORDS):
                return self._task(text, t)

        # Classifier-based simple routes for intents that do not require heavy entity extraction.
        predicted_intent, predicted_conf = self._predict_intent_local(t)
        if predicted_conf >= 0.78 and predicted_intent in {"check_balance", "list_tasks", "time_query", "greeting", "help"}:
            return self._result(text, predicted_intent, predicted_conf)

        return self._result(text, "greeting" if greeted else "chitchat", 0.5)

    @staticmethod
    def _when(t: str) -> When:
        """Read the time, also when it is said in words ('at five pm')."""
        now = datetime.now()
        when = parse_when(t, now)
        spoken = parse_when(words_to_digits(t), now)
        same = (when.status, when.moment) == (spoken.status, spoken.moment)
        return when if same else spoken  # keep 'call one friend' as it was said

    @staticmethod
    def _trim(title: str, after_cut: bool = True) -> str:
        """Remove the joining words left over at the ends of a title."""
        title = re.sub(r"^(?:(?:for|to|about|that|of|and)\s+)+|^(?:for|to|about)$", "", title.strip())
        if after_cut:
            title = re.sub(r"(?:(?:^|\s+)(?:for|to|at|on|by|in|and))+$", "", title)
        return title.strip(" -")

    def _task(self, raw_text: str, t: str, title: str = "") -> Dict[str, Any]:
        when = self._when(t)
        if not title:
            title = TASK_LEAD_RE.sub("", when.rest).strip()
            title = re.sub(r"\b(?:put|add) (?:this|that|it) (?:on|to) (?:my|the) list\b", "", title)
            title = re.sub(r"\b(?:and )?make it urgent\b|^i (?:need|have) to\b", "", title)
            title = self._trim(re.sub(r"\s+", " ", title), after_cut=when.rest != t)
        urgent = re.search(r"\b(?:urgent|important|high priority|mukkiyam)\b", t)
        entities: Dict[str, Any] = {"title": title, "priority": "high" if urgent else "medium"}
        if when.status == "ok" and when.moment:
            entities["date"] = when.moment.strftime("%Y-%m-%d %H:%M:%S")
        elif when.status == "day" and when.moment:
            entities["date"] = when.moment.strftime("%Y-%m-%d")
        elif when.status != "none":
            entities.update(self._time_question(when))
        if when.status != "none" and REPEAT_RE.search(t):
            entities["clarification_prompt"] = (
                "I can't repeat tasks. Please say it again with one date and time.")
            entities.pop("retry_text", None)
        return self._result(raw_text, "create_task", 0.85, **entities)

    def _reminder(self, raw_text: str, t: str, title: str = "") -> Dict[str, Any]:
        when = self._when(t)
        if not title:
            found = REMIND_RE.search(when.rest)
            if found:
                title = self._trim(when.rest[found.end():]) or self._trim(when.rest[:found.start()])
            else:
                title = self._trim(when.rest)
        entities: Dict[str, Any] = {"title": title or "Reminder"}
        if REPEAT_RE.search(t):
            entities["clarification_prompt"] = (
                "I can only set one-time reminders. Please say it again with one date and time.")
        elif when.status == "ok" and when.moment:
            entities["date"] = when.moment.strftime("%Y-%m-%d %H:%M:%S")
        elif when.status in ("none", "day"):
            entities["missing_entity"] = "time"
            entities["clarification_prompt"] = (
                "What time should I remind you?" if when.status == "day" else
                "When should I remind you? For example, say 'at 6 pm' or 'in 30 minutes'.")
            entities["retry_text"] = f"{t} {{answer}}"
        else:
            entities.update(self._time_question(when))
        return self._result(raw_text, "add_reminder", 0.88, **entities)

    @staticmethod
    def _time_question(when: When) -> Dict[str, str]:
        if when.status == "meridiem":
            return {
                "missing_entity": "meridiem",
                "clarification_prompt": "Did you mean AM or PM for that time?",
                "retry_text": when.retry,
            }
        return {"clarification_prompt": when.problem}

    def _money(self, raw_text: str, t: str, intent: str) -> Dict[str, Any]:
        amount, problem = parse_amount(words_to_digits(t))
        entities: Dict[str, Any] = {"clarification_prompt": problem} if problem else {"amount": amount}
        if intent == "add_expense":
            entities["category"] = next(
                (category for category, words in EXPENSE_CATEGORIES.items() if has_word(t, *words)), "other")
        return self._result(raw_text, intent, 0.9, **entities)
