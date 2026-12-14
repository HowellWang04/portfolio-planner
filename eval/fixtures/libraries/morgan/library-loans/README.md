# Library Loans

A solo analysis in R of three years of loans at the campus library.

## Data

I joined 36 monthly CSV files. 2 of them had shifted columns, which I repaired in the
import script.

## Model

I fit a linear regression of weekly loans on the exam calendar. It has an R-squared
of 0.41. Loans go up before exams, but I did not check why.

## Output

The report has one chart, drawn with ggplot2.
