# backend_api.py
import requests

def send_patient_data(mr_number, name, gender, mobile, dob):
    """
    Sends patient data to the backend API in JSON format.

    dob: string in DDMMYYYY format
    """
    # Convert DOB from DDMMYYYY → YYYY-MM-DD
    dob_dd = dob[:2]
    dob_mm = dob[2:4]
    dob_yyyy = dob[4:]
    dob_formatted = f"{dob_yyyy}-{dob_mm}-{dob_dd}"

  
    payload = {
        "Id": mr_number,
        "Name": name,
        "Gender": gender,
        "Mobile": mobile,
        "DOB": dob_formatted
    }


    try:
        response = requests.post(
            "https://bbavav2.aostasoftware.com/api/bb/verifypatient",
            headers={"Content-Type": "application/json"},
            json=payload,
            timeout=10
        )

        if response.status_code == 200:
            return True, response.json()  # Success
        else:
            return False, f"Status code: {response.status_code}, Response: {response.text}"

    except Exception as e:
        return False, str(e)
