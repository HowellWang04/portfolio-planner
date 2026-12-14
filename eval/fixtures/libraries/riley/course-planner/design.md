# Design notes

## Schema

The three of us designed the courses, sections and enrollments tables together
in week 2, then reviewed the schema with the TA. Each enrollment row references
one section and one student, with a unique key on the pair.

## Seat limits

I wrote the transaction that enforces seat limits. The enroll endpoint locks the
section row, counts active enrollments and rejects the request when the section
is full.

## Caching experiment

We tried an in-memory cache for course search. In the load test the cache
reached a 40% hit rate. I cannot say which of us tuned it, and nobody compared
response times with and without the cache.
