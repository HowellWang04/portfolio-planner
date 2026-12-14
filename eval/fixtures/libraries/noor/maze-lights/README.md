# Maze Lights

A solo toy: a wooden maze that lights the way for a marble.

## Board

An Arduino Uno runs the maze. I wrote the program in C. A pin-change interrupt wakes
the board when the marble rolls over a light sensor, so it sleeps the rest of the
time.

## Not done

The battery door does not close.
