# Link Shortener

## About

A solo web service in Python that turns long links into short codes.

## Cache test

I added a cache in front of the lookup table. The cache reached a 40% hit rate in
a test with 1,000 lookups. I never measured how long a lookup takes.
