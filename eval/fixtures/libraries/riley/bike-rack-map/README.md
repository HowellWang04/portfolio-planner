# Campus Bike Rack Map

## About

A solo project: a React and TypeScript map of 120 bike racks on campus. The web
app and its small API both start with Docker Compose.

## Why

I kept losing time looking for a rack near class, so I walked the campus and
recorded each location in a CSV file.

## Technology choices

React with Leaflet for the map. The API is a small Node service that reads the
CSV and returns the racks near a point. I packaged both services as Docker
containers so that a classmate could start the project with one command.

## How to run

Run `docker compose up`.
