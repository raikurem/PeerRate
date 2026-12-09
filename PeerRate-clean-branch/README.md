## Setup
1. Clone the repo and open the folder
2. python3 -m venv venv && source venv/bin/activate
3. pip install -r requirements.txt
4. Start MySQL, then run: mysql -u root -p < schema/schema.sql
5. Copy .env.example to .env and fill in SECRET_KEY and DB_PASSWORD
6. python main.py, then open http://127.0.0.1:5000

## Completed

- [x] Database designed
- [x] MySQL connection (`connection.py`)
- [x] Flask project and venv set up
- [x] Login page (HTML)
- [x] Signup page (HTML)
- [x] Signup route (save user with hashed password)
- [x] Login route (check credentials, use `session`)
- [x] Move DB password to `.env`
- [x] Create subjects and sections (generate join codes)
- [x] Join a section with a code
- [x] Teacher dashboard (subjects, sections, groups)
- [x] Student dashboard
- [x] Create groups and assign students
- [x] Rating form and saving ratings
- [x] Anonymous averaged results
- [x] Save table definitions to `schema.sql`
- [x] Test with real users

## To Do

- [ ] Perform more test cases
- [ ] Probably upgrade the UI
- [ ] Organize the structure of the code

