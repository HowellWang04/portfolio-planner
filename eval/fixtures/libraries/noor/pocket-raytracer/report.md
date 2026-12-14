# Pocket raytracer

## What I built

I wrote a small raytracer in C++20. It splits the picture into tiles, and a pool of
std::thread workers takes them from a queue guarded by a mutex.

## Timing

The same scene took 47 seconds with one thread and 11 seconds with eight, on a laptop
with eight cores. I ran each version three times and kept the median.

## Limits

No GPU code. Glass looks wrong.
