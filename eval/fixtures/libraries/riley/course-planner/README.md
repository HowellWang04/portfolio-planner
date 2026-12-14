# Course Planner API

A REST API that helps students plan a semester: search courses, check seats,
enroll and join a waitlist. Built for a software engineering course by a team
of three over six weeks.

## Technology choices

We chose FastAPI and Python because the request models doubled as documentation
for the web client. MySQL holds courses, sections and enrollments. Everything
runs in Docker Compose on our laptops; we did not deploy it.

## My role

I designed and implemented the /enroll and /waitlist endpoints in FastAPI,
including the SQL queries that check seat limits and prerequisites. I also wrote
the pytest suite for those rules. My teammates built course search and the web
client.

## Team process

We planned in weekly meetings. Every merge request needed one code review and
approval from a teammate before it could be merged.

## Results

The final demo covered the full enrollment flow for a sample catalog of 30
courses.

## How to run

Run `docker compose up`, then open the API documentation page.
