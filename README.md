# Smart Tender Management System

A Django-based web application designed to manage the complete tender and bidding process through a centralized platform.

## Features

- User registration and authentication
- Tender creation and management
- Online bid submission
- Bid document management
- Tender document management
- Bid evaluation and management
- Email notifications
- Online payment integration
- Admin management
- Dashboard for managing tenders and bids

## Technologies Used

- Python
- Django
- HTML
- CSS
- JavaScript
- SQLite
- Razorpay
- Gmail SMTP
- Twilio

## Project Structure

```text
tender_project/
├── bid_documents/
├── static/
├── tender_app/
├── tender_documents/
├── tender_project/
├── .env.example
└── manage.py
How to Run
Install Python.
Clone this repository.
Create and activate a virtual environment.
Install the required dependencies.
Configure the .env file using .env.example.
Run database migrations:
python manage.py migrate
Start the Django development server:
python manage.py runserver
Open the application in your browser:
http://127.0.0.1:8000/
Security

Sensitive credentials such as email passwords, API keys, payment credentials, and environment variables are not included in this repository.

Project

Smart Tender Management System

Developed as an MCA Academic Project.
