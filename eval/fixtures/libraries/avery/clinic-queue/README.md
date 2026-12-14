# Clinic Queue

Four students built a waiting-room display for a (made-up) campus clinic.

| Part | Who |
|---|---|
| Waiting-time estimate | me |
| Check-in events | me |
| Display page | Tomas |
| Admin login | Bea |

## My share

The check-in desk publishes an event for every visitor to RabbitMQ. I wrote the
consumer that reads those events and the estimate that turns them into minutes.

## Display

Tomas built the display page in Svelte.

## What we heard

We talked with 6 nurses before the first version. They asked for larger numbers.
