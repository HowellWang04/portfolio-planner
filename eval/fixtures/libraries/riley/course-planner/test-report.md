# Test report

## Coverage

I wrote 42 pytest tests for the enrollment rules: seat limits, prerequisites and
waitlist order. Our GitLab CI ran the whole suite on every merge request.

## Load test

We sent 200 requests with a small script to check that nothing crashed. The
cache hit rate was 40% in this run. Response time was not recorded.
