# Inventory Service

## About

A solo REST service that tracks items in a student makerspace. It is written in
Python 3.9 with FastAPI 0.95 and stores items in SQLite.

## Endpoints

I wrote endpoints to add, search, check out and return items. Returning an item
records who had it and for how long.

## Tests

There are 12 pytest tests for check-out and return.
