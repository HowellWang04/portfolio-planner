# Shelter Match

A web app that helps an animal shelter find homes for pets. Four students built it
for a software engineering course.

## Stack

The app uses Django and PostgreSQL. The schema has 9 tables.

## Who did what

- I built the search filters and the nightly job that emails people when a matching
  pet arrives. The job runs with Celery.
- Dana connected the Stripe checkout for donations.
- The rest of the team worked on the admin pages.

## Trying it with people

We watched 5 shelter volunteers use the search page. Three of them missed the age
filter, so we moved it to the top.
