import requests

def send_otp(mobile: str):
    url = "https://bbavav2.aostasoftware.com/api/bb/otpgenerate"
    payload = {"Mobile": mobile}
    headers = {"Content-Type": "application/json"}

    try:
        response = requests.post(url, json=payload, headers=headers, timeout=10)
        if response.status_code == 200:
            data = response.json()

            # Handle different API response formats
            if isinstance(data, dict):
                otp = data.get("OTP") or data.get("otp")
            elif isinstance(data, int):
                otp = str(data)
            elif isinstance(data, str):
                otp = data
            else:
                return False, f"Unexpected response type: {type(data)}"

            if not otp:
                return False, "OTP not found in response"

            return True, str(otp)

        return False, f"HTTP {response.status_code}: {response.text}"

    except Exception as e:
        return False, str(e)
