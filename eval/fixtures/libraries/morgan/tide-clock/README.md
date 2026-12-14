# Tide Clock

A desk clock that shows when the next high tide comes. Solo project, spring break
2026.

## How it works

- The firmware is written in **C++** for an ESP32 board.
- Every six hours it downloads tide tables over Wi-Fi and keeps the last table, so
  that the clock still works when the network is down.
- A stepper motor turns the hand.

## Power

I measured the current with a USB meter: 82 mA while it updates and 9 mA when it
sleeps. I have not measured how long a battery would last.

## Ideas

Design a circuit board for it, and maybe add a second hand for low tide.
