# Movie Recommender

A class project by two students. It suggests movies from a file of 5,000 ratings
that the course provided.

## Approach

We compared a popularity baseline with matrix factorization in Python, using
NumPy and pandas. We chose matrix factorization because it handled users with
few ratings better in our notebook.

## My part

I built the offline evaluation: a Python script that splits the ratings, trains
each model and reports precision at 10. I also wrote the data loading code with
pandas.

## Result

Together we reached a precision at 10 of 0.21, compared with 0.14 for the
popularity baseline.
