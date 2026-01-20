# chat_controller.py
from concurrent.futures import process
from html import entities
import json
import re
from datetime import datetime
from services.department_services import get_departments
from services.doctor_services import get_doctors
from llm.ollama_client import client
from config.settings import MODEL
from prompts.system_prompt import SYSTEM_PROMPT  # reuse your existing prompt
from services.create_backend_api import send_patient_data
from services.send_otp_api import send_otp
from services.slot_services import get_appointment_slots
from datetime import datetime, timedelta
from rapidfuzz import process, fuzz
  
# ---------------- HELPER ----------------
APPOINTMENT_KEYWORDS = [
    "appointment", "book", "doctor", "consult", "visit", "checkup"
]
 
GREETING_KEYWORDS = [
    "hi", "hello", "hey", "good morning", "good afternoon", "good evening"
]

# ---------------- EDITABLE CONFIRMATION FIELDS ----------------
EDITABLE_FIELDS = {
    "name": "NAME",
    "gender": "GENDER",
    "prefer": "GENDER",
    "dob": "DOB",
    "date of birth": "DOB",
    "phone": "MOBILE",
    "mobile": "MOBILE",
    "phone number": "MOBILE"
}

# ---------------- YES / NO (VOICE SAFE) ----------------
YES_WORDS = {"yes", "y", "yeah", "ya", "ok", "okay", "correct", "continue"}
NO_WORDS  = {"no", "n", "nope", "nah", "wrong", "edit"}

 
def is_appointment_intent(user_text):
    text = user_text.lower().strip()
    return any(k in text for k in APPOINTMENT_KEYWORDS + GREETING_KEYWORDS)
 
 
# ================= SESSION STATE =================
class SessionState:
    def __init__(self):
        self.step = "START"
        self.department = None
        self.suggested_department = None
        self.doctor = None
        self.visit_type = None
        self.slot = None
        self.registered = None
        self.mr_number = None
        self.name = None
        self.gender = None
        self.dob = None
        self.mobile = None
        self.confirmation = None
        self.otp_consent = None
 
        # OTP related
        self.generated_otp = None
        self.otp_verified = False
        #added becuase its an out of scope
        self.pending_out_of_scope = False
        self.pending_department = None
        self.pending_doctor = None

 
# In-memory session (single user)
session_state = SessionState()
 
# ================= SAFE JSON PARSER =================
def safe_parse_json(text: str):
    try:
        return json.loads(text)
    except Exception:
        match = re.search(r"\{.*\}", text, re.DOTALL)
        if match:
            try:
                return json.loads(match.group(0))
            except Exception:
                pass
    return {"intent": "OUT_OF_SCOPE", "entities": {}}
 
# ================= NORMALIZE LLM OUTPUT =================
def normalize_llm_output(llm_output: dict):
    if "suggested_department" in llm_output:
        llm_output.setdefault("entities", {})
        llm_output["entities"]["suggested_department"] = llm_output["suggested_department"]
    if llm_output.get("entities", {}).get("health_problem"):
        llm_output["intent"] = "HEALTH_PROBLEM"
    return llm_output

def normalize_llm_output(llm_output: dict):
    # Robust intent normalization
    if "intent" in llm_output and isinstance(llm_output["intent"], str):
        llm_output["intent"] = llm_output["intent"].upper().strip().replace(" ", "_") # Handle "HEALTH PROBLEM"

    if "suggested_department" in llm_output:
        llm_output.setdefault("entities", {})
        llm_output["entities"]["suggested_department"] = llm_output["suggested_department"]
    
    # If health_problem entity exists, FORCE intent to HEALTH_PROBLEM
    if llm_output.get("entities", {}).get("health_problem") or llm_output.get("entities", {}).get("symptom"):
        llm_output["intent"] = "HEALTH_PROBLEM"
        
    return llm_output
 
# ---------------- EXTRACTION HELPER ----------------
def get_extraction_prompt(user_text, options, context):
    options_text = ", ".join(options)
    return f"""
You are an extraction assistant. The user is in the middle of a hospital booking flow.
CONTEXT: Choosing {context}
OPTIONS: {options_text}
USER MESSAGE: "{user_text}"

TASK: Identify which option the user is selecting.
- If they mentioned one of the options clearly (even with extra words), return EXACTLY that option name.
- If they are unsure or didn't mention any option, return "NONE".
- Return ONLY the option name or "NONE". No explanation.
"""

def normalize_name(text: str):
    text = text.lower()
    text = re.sub(r'\b(dr|doctor|sir|madam)\b', '', text)
    text = re.sub(r'[^\w\s]', '', text)  # remove dots, commas
    text = re.sub(r'\s+', ' ', text).strip()
    return text


def extract_choice(user_text, options, context, use_llm=True):
    user_text_norm = normalize_name(user_text)

    #  Exact / substring match (fast)
    for opt in options:
        if normalize_name(opt) in user_text_norm:
            return opt

    # Fuzzy match (voice tolerant)
    normalized_options = {opt: normalize_name(opt) for opt in options}

    best = process.extractOne(
        user_text_norm,
        list(normalized_options.values()),
        scorer=fuzz.token_set_ratio
    )

    if best:
        best_match, score, _ = best
        if score >= 70:  # voice-safe threshold
            for original, norm in normalized_options.items():
                if norm == best_match:
                    return original

    #  LLM fallback (last resort)
    if use_llm:
        try:
            response = client.chat.completions.create(
                model=MODEL,
                messages=[
                    {"role": "system", "content": get_extraction_prompt(user_text, options, context)}
                ],
                temperature=0
            )
            result = response.choices[0].message.content.strip().split('\n')[0].strip('."\'')
            for opt in options:
                if result.lower() == opt.lower():
                    return opt
        except Exception as e:
            print(f"Extraction Error: {e}")

    return None

def normalize_doctor_name(text: str) -> str:
    text = text.lower()
    text = re.sub(r'\b(dr|doctor|sir|madam)\b', '', text)
    text = re.sub(r'[^\w\s]', '', text)
    text = re.sub(r'\s+', ' ', text).strip()
    return text

def normalize_text(text: str) -> str:
    return re.sub(r'\s+', ' ', re.sub(r'[^\w\s]', '', text.lower())).strip()

def extract_doctor_from_voice(user_text, doctors):
    user_norm = normalize_doctor_name(user_text)

def extract_doctor_from_voice(user_text, doctors):
    user_norm = normalize_doctor_name(user_text)
    doctor_map = {d: normalize_doctor_name(d) for d in doctors}

    # Substring match
    direct_matches = [
        original for original, norm in doctor_map.items()
        if norm in user_norm or user_norm in norm
    ]

    if direct_matches:
        return direct_matches, 95

    # Fuzzy match
    matches = process.extract(
        user_norm,
        doctor_map.values(),
        scorer=fuzz.token_set_ratio,
        limit=5
    )

    fuzzy_matches = []
    for norm_name, score, _ in matches:
        if score >= 70:
            for original, norm in doctor_map.items():
                if norm == norm_name:
                    fuzzy_matches.append(original)

    return list(set(fuzzy_matches)), max([m[1] for m in matches], default=0)


# ================= CHAT BOT ENTRY =================
async def chat_bot(request):
    data = await request.json()
    user_message = data.get("message") or "I want to book an appointment"
 
    departments = get_departments() or []
    doctors = get_doctors() or []
 
    if user_message.lower() in {"request medical appointment", "start appointment"}:
        return {"reply": process_flow(
            {"intent": "DIRECT"},   # fake intent to start flow
            session_state,
            user_message,
            get_doctors(),
            get_departments()
        )}
   
    # ---------------- FAST PATH: skip LLM for steps after START ----------------
    if session_state.step != "START":
        reply = process_flow(
            {"intent": "DIRECT"},
            session_state,
            user_message,
            doctors,
            departments
        )
        return {"reply": reply}
 
    # ---------------- CALL LLM ONLY AT START ----------------
    # ---------------- START STEP CHECK ----------------
    if session_state.step == "START":
    #  If user clearly wants to book or says greeting
        if is_appointment_intent(user_message):
            session_state.step = "DEPARTMENT"
        # Immediately ask for department using friendly AI reply
            return {"reply": "Hi 👋 Let's get started with your appointment.~"
                         "Please choose a department:~" +
                         "".join(f" **{d}**" for d in departments)}
 
    # Call LLM only if user input is not clearly appointment/greeting
        response = client.chat.completions.create(
            model=MODEL,  
            messages=[
            {"role": "system", "content": SYSTEM_PROMPT},
            {"role": "user", "content": user_message}
            ],
            extra_body={
            "options": {
                "num_ctx": 512,
                "num_predict": 20,
                "temperature": 0.7,
                "top_k": 10,
                "top_p": 0.9
            }
        }
    )
 
    llm_output_raw = response.choices[0].message.content
    print("RAW LLM OUTPUT:", llm_output_raw)
 
    llm_output = safe_parse_json(llm_output_raw)
    llm_output = normalize_llm_output(llm_output)
    print("PARSED LLM OUTPUT:", llm_output)
 
    # If LLM says OUT_OF_SCOPE, force DEPARTMENT step
    if llm_output.get("intent") == "OUT_OF_SCOPE":
        session_state.step = "DEPARTMENT"
        return {"reply": "I am sorry, I am here to book appointment.~ "
                         "You can start booking appointment now.~ "
                         "Please choose a department:~" +
                         "".join(f" **{d}**" for d in departments)}
 
    # Normal flow
    reply = process_flow(
        llm_output,
        session_state,
        user_message,
        doctors,
        departments
    )
 
    return {"reply": reply}
 
def reset_session():
    global session_state
    session_state = SessionState()
   
 
def resolve_date(text):
    today = datetime.today()
    text = text.lower()
 
    if "today" in text:
        return today.strftime("%Y-%m-%d")
    if "tomorrow" in text:
        return (today + timedelta(days=1)).strftime("%Y-%m-%d")
 
    return None
   
def process_flow(llm_output, state: SessionState, user_message: str, doctors: list, departments: list):
    intent = llm_output.get("intent")
    entities = llm_output.get("entities", {})
 
    dept_map = {d.lower(): d for d in departments}
    user_text = user_message.lower().strip()
 
    # Fast start for button click
    if llm_output.get("intent") == "DIRECT" and state.step == "START":
        state.step = "DEPARTMENT"
        return "Great! Let's get started with your appointment.~Please choose a department:~" + \
               ''.join(f" **{d}**" for d in departments)
 
    # ---------------- START STEP ----------------
    if state.step == "START":
 
        # ---------- GREETING ----------
        if intent == "GREETING":
            # You can also make it dynamic based on time of day
            hour = datetime.now().hour
            if 5 <= hour < 12:
                greet_text = "Good morning"
            elif 12 <= hour < 16:
                greet_text = "Good afternoon"
            else:
                greet_text = "Good evening"
 
            # Friendly AI style response
            state.step = "DEPARTMENT"
            return f"{greet_text}! I'm your hospital assistant AI." \
                   f"~You are looking for a doctor in which department?:" "~" + \
                  "".join(f" **{d}**" for d in departments)
 
       
    # ---------- HEALTH PROBLEM ----------
    # ---------- HEALTH PROBLEM ----------
    if intent == "HEALTH_PROBLEM" and entities.get("health_problem"):
        suggested = entities.get("suggested_department")    
        health_problem = entities.get("health_problem")
 
# normalize suggested_department
        if isinstance(suggested, list):
            suggested = suggested[0] if suggested else None
 
#  FIX 2: HARD VALIDATION (NO HALLUCINATION)
        if not isinstance(suggested, str) or suggested.lower() not in dept_map:
            suggested = "GENERAL MEDICINE"
 
        state.suggested_department = dept_map.get(
            suggested.lower(),
            "GENERAL MEDICINE"
        )
 
   
        state.step = "DEPARTMENT"
 
    # FIX 3: SAFE, DOCTOR-FIRST MESSAGE (NO DIAGNOSIS)
        return (
            "I’m not able to determine the exact condition based on symptoms alone.\n"
            f"A doctor from our *{state.suggested_department}* department "
            "would be the right specialist to consult.\n"
            "Do you want to continue with this department, or choose another?\n"
            + "\n".join(f"**{d}**" for d in departments)
        )
 
    # ---------------- DEPARTMENT STEP ----------------
    if state.step == "DEPARTMENT":
        user_norm = normalize_text(user_message)

    #  EXACT MATCH → auto select
        for dept in departments:
            if user_norm == normalize_text(dept):
                state.department = dept
                state.step = "DOCTOR"
                return "Please choose a doctor:~" + "".join(f"**{d}**" for d in doctors)
    #  FUZZY / PARTIAL MATCH → MULTIPLE SUPPORT
        matches = process.extract(
            user_norm,
            [normalize_text(d) for d in departments],
            scorer=fuzz.token_set_ratio,
            limit=5
        )
        matched_departments = [
            dept for dept in departments
            if any(
                normalize_text(dept) == m and score >= 70
                for m, score, _ in matches
            )
        ]

    # Multiple departments
        if len(matched_departments) > 1:
            return (
                "I found multiple matching departments. Please choose one:~"
                + "".join(f"**{d}**" for d in matched_departments)
            )
    # Single department → confirm
    
        if len(matched_departments) == 1:
            state.pending_department = matched_departments[0]
            state.step = "CONFIRM_DEPARTMENT"
            return (
                f"Are you referring to *{state.pending_department}* department?~"
                "**Yes** **No**"
            )

        return "Please select a valid department from the list."

    # ---------------- CONFIRM DEPARTMENT ----------------
    if state.step == "CONFIRM_DEPARTMENT":
        if user_text in {"yes", "y"}:
            state.department = state.pending_department
            state.pending_department = None
            state.step = "DOCTOR"
            return (
            "Please choose a doctor from the list:~"
            + "".join(f"**{d}**" for d in doctors)
        )

        if user_text in {"no", "n"}:
            state.pending_department = None
            state.step = "DEPARTMENT"
            return (
                "Okay 👍 Please choose a department:~"
                + "".join(f"**{d}**" for d in departments)
            )

        return "Please confirm~**Yes** **No**"

    if state.step == "CONFIRM_DOCTOR":
        if user_text in {"yes", "y"}:
            state.doctor = state.pending_doctor
            state.pending_doctor = None
            state.step = "SLOT"

            slots = get_appointment_slots()
            if not slots:
                return "Sorry, no slots are available right now."

            state.available_slots = slots
            return "Available slots:~" + "".join(f"**{s}**" for s in slots)
        if user_text in {"no", "n"}:
            state.pending_doctor = None
            state.step = "DOCTOR"
            return (
            "Okay 👍 Please choose a doctor:~"
            + "".join(f"**{d}**" for d in doctors)
        )

        return "Please confirm~**Yes** **No**"

   
   # ---------------- DOCTOR STEP ----------------
    # ---------------- DOCTOR STEP ----------------
    if state.step == "DOCTOR":
        doctors = get_doctors()
        matched_doctors, score = extract_doctor_from_voice(user_message, doctors)

    
        if not matched_doctors:
            return "Please choose a doctor:~" + "".join(f"**{d}**" for d in doctors)

    
        if len(matched_doctors) > 1:
            return (
            "I found multiple matching doctors. Please choose one:~"
            + "".join(f"**{d}**" for d in matched_doctors)
        )

    # Single doctor but low confidence
        if score < 85:
            state.pending_doctor = matched_doctors[0]
            state.step = "CONFIRM_DOCTOR"
            return f"Did you mean **{matched_doctors[0]}**?~**Yes** **No**"

   
        state.doctor = matched_doctors[0]
        state.step = "SLOT"

        slots = get_appointment_slots()
        if not slots:
            return "Sorry, no slots are available right now."

        state.available_slots = slots
        return "Available slots:~" + "".join(f"**{s}**" for s in slots)
    

    # ---------------- SLOT STEP ----------------
    if state.step == "SLOT":
        slots = getattr(state, "available_slots", [])
 
    # Normalize user input
        user_input_normalized = user_text.strip().lower().replace("–", "-")  # replace fancy dash
        matched = next(
            (s for s in slots if s.strip().lower().replace("–", "-") == user_input_normalized),
            None
        )
 
        if not matched:
            return "Please select a valid slot:~" + " ".join(f"**{s}**" for s in slots)
 
        state.slot = matched
        state.step = "NAME"
        return "Got it 👍 Let's take your information.~Please enter the your name:"
 
    # ---------------- CONFIRM DOCTOR ----------------
    if state.step == "CONFIRM_DOCTOR":
        doctors = get_doctors()

    # If user repeats / clicks the same doctor → accept
        if normalize_name(user_message) == normalize_name(state.pending_doctor):
            state.doctor = state.pending_doctor
            state.pending_doctor = None
            state.step = "SLOT"

            slots = get_appointment_slots()
            if not slots:
                return "Sorry, there are no available slots right now."

            state.available_slots = slots
            return "Available slots:~" + " ".join(f"**{s}**" for s in slots)
    # Otherwise → fallback to full list
        state.pending_doctor = None
        state.step = "DOCTOR"
        return (
            "Please choose a doctor from the list:~"
            + " ".join(f"**{d}**" for d in doctors)
        )


 
    # ---------------- NAME STEP ----------------
    if state.step == "NAME":
        name = user_message.strip()
        if not name:
            return "Could you please provide your name?"
        state.name = name
        state.step = "GENDER"
        return "Please select gender~**Male** **Female**"
 
    # ---------------- NAME STEP ----------------
 
   
    # ---------------- GENDER STEP ----------------
    if state.step == "GENDER":
        if user_text in {"male", "female"}:
            state.gender = user_text.capitalize()
            state.step = "DOB"
            return "Please share your date of birth"
        else:
            return "Please select your gender~**Male** **Female**"
 
 
   
    # ---------------- DOB STEP ----------------
    if state.step == "DOB":
        dob_text = user_message.strip()
 
    # accept only numbers
        state.dob = dob_text
        state.step = "MOBILE"
        return "Please enter your 10-digit mobile number:"
 
 
 
    # ---------------- MOBILE STEP ----------------
    if state.step == "MOBILE":
        mobile = user_message.strip()
 
    # Only accept exactly 10 digits
        if mobile.isdigit() and len(mobile) == 10:
            state.mobile = mobile
            state.step = "CONFIRMATION"
 
        # Show all entered details
            details = (
                f"Please confirm your details:~\n"
                f"$Name: {state.name}$"
                f"$prefer: {state.gender}$"
                f"$DOB: {state.dob}$"
                f"$Phone number: {state.mobile}$"
            )
 
            print('details')
            return details + "~Are the entered details correct?~**Yes** **No**"
    # If invalid input, repeat prompt
        return "Please enter your 10-digit mobile number:"
 
   
    # ---------------- CONFIRMATION ----------------
    if state.step == "CONFIRMATION":
        if user_text in {"yes", "y"}:
            state.step = "OTP_CONSENT"
            return "Can we send OTP to this mobile number?~**Yes** **No**"

        elif user_text in {"no", "n"}:
            state.step = "EDIT_CHOICE"
            return (
                "Which detail would you like to edit?~"
                "**Name** **Gender** **DOB** **Phone number**"
            )
        else:
            return "Please confirm: Are the entered details correct?~**Yes** **No**"

    edit_text = user_text.strip().lower()

    
    # ---------------- EDIT CHOICE ----------------
    if state.step == "EDIT_CHOICE":
        edit_text = user_text.strip().lower()

        if edit_text == "name":
            state.step = "EDIT_NAME"
            return "Please enter your correct name:"

        if edit_text in {"gender", "prefer"}:
            state.step = "EDIT_GENDER"
            return "Please select gender~**Male** **Female**"

        if edit_text in {"dob", "date of birth"}:
            state.step = "EDIT_DOB"
            return "Please enter your date of birth:"

        if edit_text in {"phone", "mobile", "phone number"}:
            state.step = "EDIT_MOBILE"
            return "Please enter your 10-digit phone number:"

        return (
        "You can edit only the following details:~"
        "**Name** **Gender** **DOB** **Phone number**"
    )

    # ---------------- EDIT NAME ----------------
    if state.step == "EDIT_NAME":
        state.name = user_message.strip()
        state.step = "CONFIRMATION"
        return show_confirmation(state)

# ---------------- EDIT GENDER ----------------
    if state.step == "EDIT_GENDER":
        if user_text in {"male", "female"}:
            state.gender = user_text.capitalize()
            state.step = "CONFIRMATION"
            return show_confirmation(state)
        return "Please select gender~**Male** **Female**"

# ---------------- EDIT DOB ----------------
    if state.step == "EDIT_DOB":
        state.dob = user_message.strip()
        state.step = "CONFIRMATION"
        return show_confirmation(state)

# ---------------- EDIT PHONE ----------------
    if state.step == "EDIT_MOBILE":
        if user_text.isdigit() and len(user_text) == 10:
            state.mobile = user_text
            state.step = "CONFIRMATION"
            return show_confirmation(state)
        return "Please enter a valid 10-digit phone number:"
    # ---------------- OTP CONSENT ----------------
    if state.step == "OTP_CONSENT":
        if user_text in {"yes", "y"}:
            success, otp = send_otp(state.mobile)
            if not success:
                return f" Failed to send OTP: {otp}"
            state.generated_otp = otp
            state.step = "OTP_VERIFY"
            mobile = str(state.mobile)
            masked_mobile = "######" + mobile[-4:]
            return f"A verification code (OTP) has been sent to {masked_mobile}.\nPlease enter it to confirm:"
        elif user_text in {"no", "n"}:
            state.step = "MOBILE"
            return "Okay 👍 Please enter a different mobile number:"
        else:
            return "Can we send OTP to this mobile number?~**Yes** **No**"
 
    # ---------------- OTP VERIFY ----------------
    if state.step == "OTP_VERIFY":
        entered_otp = user_message.strip()
        if entered_otp == state.generated_otp:
            state.otp_verified = True
            state.step = "DONE"
            return "Your appointment is successfully confirmed! We look forward to seeing you. Take care!~😊"
        else:
            return " Invalid OTP.~Please re-enter the OTP:"
 
    return "Sorry, I didn't understand that. Please try again."
   
def show_confirmation(state):
    return (
        f"Please confirm your details:~\n"
        f"$ Name: {state.name}$"
        f"$prefer: {state.gender}$"
        f"$DOB: {state.dob}$"
        f"$Phone number: {state.mobile}$"
        "~Are the entered details correct?~**Yes** **No**"
    )
