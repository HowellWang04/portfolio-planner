# Air Quality Report

## About

A solo analysis of air quality readings from 8 public sensors over 12 months,
written for a statistics course.

## Data cleaning

I wrote a Python script that reads the monthly CSV files, drops duplicate rows
and flags gaps longer than 6 hours. About 3% of the rows were duplicates.

## Queries

I loaded the cleaned readings into SQLite and wrote SQL queries for daily
averages by sensor and by month.

## Charts

The report has 6 charts made with Matplotlib. Each chart names the query that
produced it, so a reader can check the numbers.

## Limits

Readings were highest in July. I did not test whether the difference was
statistically significant.
