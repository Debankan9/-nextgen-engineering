# NextGen Engineering – MCQ Examination Portal

A Flask + SQLite examination portal for NextGen Engineering. SQLite is built into Python; no database server installation is required.

## Requirements
- Python 3.10 or newer
- Windows 10/11

This quick-start version serves the complete responsive website from Flask. It does not require Node.js or a separate frontend build.

## Windows quick start

1. Extract the ZIP file.
2. Open the extracted `nextgen-engineering` folder in VS Code.
3. Open Terminal (PowerShell) in that folder.
4. Create and activate a virtual environment:

```powershell
py -m venv .venv
.\.venv\Scripts\Activate.ps1
```

If PowerShell blocks activation, use `Set-ExecutionPolicy -Scope Process -ExecutionPolicy Bypass` and activate again.

5. Install dependencies:

```powershell
pip install -r requirements.txt
```

6. Start the website:

```powershell
python app.py
```

The first run automatically creates `nextgen_engineering.db`, all tables, and the four initial subjects.

Open http://127.0.0.1:5000

## Initial administrator

On first run, the terminal prints the initial admin credentials:
- Email: `admin@nextgen.local`
- Password: `ChangeMe123!`

Log in with these credentials and change the password before real use. For a fresh database, you can set `ADMIN_EMAIL` and `ADMIN_PASSWORD` environment variables before starting the app. To create another admin, use:

```powershell
flask --app app create-admin
```

## How to use

1. Log in as admin.
2. Open **Subjects** to add or deactivate subjects.
3. Open **Exams** and create a set, password, and duration.
4. Open **Questions** beside that set and add MCQs, correct options, and marks.
5. Students register from the home page, log in, choose an exam, enter its password, and take the test.
6. Admin can view all attempts and download a CSV result export.
7. Admin can download a SQLite database backup from the dashboard.

## Important limitations and deployment notes

- Browser tab visibility/focus monitoring is best-effort. Browsers and Android do not expose reliable device-wide app-switch detection. `beforeunload` is not guaranteed to run. Do not treat this as a high-stakes proctoring system.
- This is a working local MVP. Before public deployment, set a long random `SECRET_KEY`, change the initial admin password, use HTTPS, configure secure cookies, add CSRF protection and rate limiting, and use a production WSGI server. Never expose Flask debug mode publicly.
- The exam password is stored as a one-way hash. Questions and correct answers are not sent to the student browser.
- Student answers are saved when an option is selected. The server calculates marks on submission.
- Excel export is not included; CSV export opens in Excel.
- This version is intentionally self-contained to get the portal running quickly without Node.js or database setup.

## Database backup
Use **Download database backup** in the admin dashboard. Keep backups in a safe location.
