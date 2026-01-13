import requests

DOCTOR_URL = "https://bbavav2.aostasoftware.com/api/bb/getdoctors"


def get_doctors():
    try:
        res = requests.get(DOCTOR_URL, timeout=10)
        res.raise_for_status()
        data = res.json()
        # Only return names
        return [d["Name"] for d in data if "Name" in d]
    except Exception as e:
        print("Doctor fetch error:", e)
        return []
