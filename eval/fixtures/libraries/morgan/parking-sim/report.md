# Parking Garage Simulator: report

## Summary

I wrote the simulator in Rust to compare two ways of sending cars to free spaces.

## Results

With 400 cars, the nearest-space rule gave an average search time of 74 seconds.
The zone rule gave 61 seconds. Both numbers come from one simulated day, so they
say nothing about a real garage.

## Checks

There are 23 property tests. One of them found that two cars could get the same
space, and I fixed that bug.
