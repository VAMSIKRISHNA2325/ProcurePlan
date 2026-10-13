# Independent calculation fixtures

These are reference expectations for tests to be implemented, not passing application tests. Keep pure function inputs explicit, including as-of date. Use 1e-9 numeric tolerance for these float64 examples and exact Decimal expectations for money.

## Factor Rating

Two eligible contractors have experience values A=100, B=80 (benefit) and lead values A=10, B=20 (cost). Weights are 0.6 and 0.4. Normalized values are A=(100,100), B=(80,50). Expected scores: A=100, B=68. A third contractor failing mandatory capacity is excluded before normalization even if its raw experience is larger. Also test all-zero benefit, zero invalid cost, missing history, equal values and negative/nonfinite values.

## Contractor award

Two compliant bids have evaluated costs A=10,000,000 and B=11,000,000 INR, and technical scores A=80, B=90. Commercial scores are A=100, B=90.9090909091. At 70:30, final scores are A=86, B=90.2727272727, so B ranks above A. Factor Rating must not affect these outputs. A third bid with technical score 65 is excluded even if cheaper; it must not enter the lowest-cost denominator.

If an omitted mandatory item costs 200,000 on the approved evaluation basis, a 10,000,000 quoted total becomes 10,200,000 evaluated cost. Store that adjustment separately. A lower-spec transformer remains noncompliant until corrected or explicitly accepted as technically equivalent by the reviewer.

## AHP

Consistent local matrix: [[1,2,4],[0.5,1,2],[0.25,0.5,1]]. Expected geometric-mean weights are [4/7,2/7,1/7], dominant eigenvalue 3, CI 0 and CR 0 within tolerance.

Inconsistent local matrix: [[1,5,9],[1/5,1,7],[1/9,1/7,1]]. For a reciprocal 3 by 3 matrix, with r=(5*7)/9, the dominant eigenvalue is 1+cuberoot(r)+cuberoot(1/r). Expected CR=(lambda_max-3)/(2*0.58)=0.17971427575388504, displayed 0.18. Approval must fail. Put this matrix inside a three-subcriterion quality group and one criterion in each other strategic group, giving six total supplier criteria.

For customer groups cost=0.3, quality=0.4, schedule=0.2 and risk=0.1, the consistent quality matrix gives global quality leaf weights [0.228571428571,0.114285714286,0.057142857143]. Other groups retain 0.3, 0.2 and 0.1 respectively. Global weights total 1 and quality leaves total 0.4.

Test one criterion, two reciprocal criteria, incomplete matrix, zero and negative entries, invalid reciprocity, CR equality boundary and display rounding. Boundary approval logic can be tested independently with diagnostic inputs 0.10 and 0.1000001; do not claim both values came from a scale-valid matrix unless such a fixture is provided.

## TOPSIS

Two alternatives A=[100,10] and B=[200,20], with both criteria costs and weights [0.5,0.5], yield C(A)=1 and C(B)=0. The lower cost supplier is ideal on both. For two identical alternatives, return a shared tie with closeness 0.5 under the declared policy. One alternative is a sole eligible offer, not evidence of superiority. Zero alternatives blocks sourcing. Test cost/benefit reversal, zero-norm column, insertion-order independence, nonfinite data and missing criteria.

## Portfolio

Package P1 has supplier A score 0.9 cost 100, supplier B score 0.8 cost 90. P2 has supplier A score 0.7 cost 100, supplier B score 0.95 cost 120. Each offer is eligible with sufficient capacity, no coordination charge, gamma=0.

Unconstrained rank-one portfolio is P1/A plus P2/B: score 1.85, cost 220, two suppliers. With max suppliers=1 and budget=210, B/B is feasible at score 1.75 and cost 210; A/A is feasible at score 1.6 and cost 200, so B/B wins. With budget=205, A/A wins. With budget=190, no one-supplier plan is feasible, even though B/A at cost 190 would satisfy budget if the supplier count rule were removed.

If supplier B has capacity for only one package in the shared fixture unit/time window, B/B becomes infeasible and A/A wins at budget 210. Do not relax constraints silently. Exhaustively enumerate these four combinations as the independent solver oracle. Separately test the 8-package seeded case with six initial winners and a feasible four-supplier alternative.

## Schedule

Use integer calendar-day offsets to isolate arithmetic: activity early start=100, staging buffer=2, supplier lead time=30, safety=3, approval duration=4. ROS=98, latest release=65, latest initiation=61. At as-of day 60, initiation slack=1. At 61 it is 0; at 62 it is -1. Moving the predecessor constraint ten days later makes all affected dates ten days later, while a released commitment remains unchanged. Changing only a target completion date does not shift the activity network automatically.

## Receipts and KPIs

A planned 100-unit delivery is due at the reporting cutoff. It receives 60 units after its due date, with finalized inspection of 50 accepted and 10 rejected. Received=accepted+rejected+pending=60. QAR=50/60*100=83.3333333333 percent. The due commitment is not completed on time, so OTD=0/1=0 percent. Forty original units remain unreceived; ten rejected units require their own disposition or replacement record. Replaying the receipt's idempotency key must leave totals unchanged.

For price accuracy, quoted=100 and final=110 gives 90 percent; quoted=0 is unavailable/invalid; quoted=100 and final=250 yields raw -50 percent and disclosed index input 0 under the bounded policy. Do not overwrite raw evidence when transforming an index component.

## Cross-cutting cases

Quote revision, criteria change, BOQ change and approved guardrail amendment must each create stale dependent recommendations. A new run must preserve its predecessor and exact snapshots. Demonstrate competing requests for the last budget/capacity balance, simultaneous contractor awards and duplicate PO releases. No API should commit a result that only passed an earlier, unlocked check.
