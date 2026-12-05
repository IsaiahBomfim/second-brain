"""One-time local script: log in to Google and get a refresh token.

Run it on your own computer (NOT on GitHub Actions):
    python auth_setup.py

A browser window opens, you approve access, and the script prints three lines
you paste into .env (and later into GitHub Secrets). The refresh token is a
long-lived key that lets the app get fresh access without a browser.
"""

from google_auth_oauthlib.flow import InstalledAppFlow

from config import SCOPES


def main():
    flow = InstalledAppFlow.from_client_secrets_file("credentials.json", SCOPES)
    # access_type=offline + prompt=consent forces Google to hand back a refresh
    # token every time (it otherwise skips it if you've approved before).
    creds = flow.run_local_server(port=0, access_type="offline", prompt="consent")

    if not creds.refresh_token:
        raise SystemExit("Google didn't return a refresh token. Try running again.")

    print("\nSuccess! Put these lines in your .env file (do NOT commit it):\n")
    print(f"GOOGLE_CLIENT_ID={creds.client_id}")
    print(f"GOOGLE_CLIENT_SECRET={creds.client_secret}")
    print(f"GOOGLE_REFRESH_TOKEN={creds.refresh_token}")
    print("\nLater you'll save the same three values as GitHub Actions secrets.")


if __name__ == "__main__":
    main()
