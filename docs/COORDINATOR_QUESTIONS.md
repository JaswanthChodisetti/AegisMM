# Questions for Tournament Coordinator

## Priority 1: Protocol Specification (Critical)

1. **Input Format:** What is the exact format for market data snapshots?
   - Expected fields: timestamp, symbol, bids (price, qty, order_count), asks (price, qty, order_count)?
   - Is it JSON, protobuf, or another format?
   - What is the update frequency (every tick, continuous stream)?

2. **Output Format:** What is the expected format for orders?
   - Required fields: client_order_id, side, price, quantity, order_type?
   - How should `strategy_id` be set (predefined, configurable, auto-generated)?
   - Is partial modification supported, or only cancel+resubmit?

3. **Fill Reports:** How are executions reported back?
   - Fields: fill_id, client_order_id, price, quantity, fee, timestamp?
   - Real-time callback or batched file/output?

## Priority 2: Environment Constraints

4. **Runtime Limits:** Are there time, memory, or CPU constraints?
   - Maximum wall-clock time per decision cycle?
   - Memory limits (MB)?

5. **Network Access:** May the agent make network connections?
   - Outbound HTTP/HTTPS?
   - TCP/UDP sockets?

6. **Dependencies:** Can external libraries be used?
   - Are pip packages allowed?
   - Is a pre-built container provided?

## Priority 3: Scoring & Ranking

7. **Scoring Formula:** How is performance scored?
   - Net P&L after fees?
   - Sharpe ratio?
   - Max drawdown penalty?

8. **Tie-Breaking:** If two agents have same score?
   - Higher P&L in crash scenario?
   - Submission order?

## Priority 4: Tournament Logistics

9. **Repository Access:** Should the submitter have write access?
   - Public or private repository?
   - Who is added as collaborator?

10. **Submission Process:** How to submit the entry?
    - Git commit and push to specific branch?
    - Archive upload?
    - What branch name to target?

## Priority 5: Integration Testing

11. **Test Harness:** How to verify compatibility before submission?
    - Is there a test mode?
    - Sample input files provided?

12. **Validation:** When will the entry be validated?
    - Before deadline?
    - Any pre-submission checks?