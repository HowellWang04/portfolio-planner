# Tiny Compiler

## About

A solo compiler for a small teaching language, written in Java for a compilers
course. It has a lexer, a recursive-descent parser, a type checker and a code
generator for a stack machine.

## Tests

I wrote 96 JUnit tests. Each language feature has at least one program that must
compile and one program that must be rejected.

## What I would change

Error messages only report the first mistake in a file.
