import requests

DEPARTMENT_URL = "https://bbavav2.aostasoftware.com/api/bb/getdepartments"


def get_departments():
    try:
        res = requests.get(DEPARTMENT_URL, timeout=10)
        res.raise_for_status()
        data = res.json()
        # Only return names
        return [d["Name"] for d in data if "Name" in d]
    except Exception as e:
        print("Department fetch error:", e)
        return []
