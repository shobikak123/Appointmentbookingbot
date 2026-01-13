import requests

SLOT_URL = "https://bbavav2.aostasoftware.com/api/bb/appointmentslots"

def get_appointment_slots():
    """
    Fetch available appointment slots from API.
    Returns list of slot strings directly.
    """
    payload = {
        "Id": "1",      # dummy value
        "DOB": "2026-01-08"  # dummy value
    }

    try:
        res = requests.post(
            SLOT_URL,
            json=payload,
            headers={"Content-Type": "application/json"},
            timeout=10
        )
        res.raise_for_status()
        data = res.json()

        # If API already returns list of strings, return directly
        if isinstance(data, list):
            return [str(s) for s in data]  # convert each item to string just in case

        return []

    except Exception as e:
        print("Slot fetch error:", e)
        return []
