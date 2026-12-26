# Trading, Execution & Risk Controls

## 1. Demo-only enforcement

Version 1 must be technically incapable of live trading:
- Require an explicit configuration value such as `TRADING_MODE=demo`.
- Inspect MT5 account metadata at startup and before every order.
- Reject if account is not positively identified as demo, if identity is ambiguous, or if terminal/account changes.
- No UI control or environment override may enable live trading in v1.
- Add automated tests proving live-account conditions are rejected.

## 2. Decision and order separation

Agent 6 creates a proposal. Agent 8 independently approves/rejects and sizes it. Agent 7 alone can submit it. LLM output is never passed directly to MT5.

## 3. Risk calculation

Calculate monetary risk to stop using broker contract specifications and account-currency conversion. Respect tick size/value, contract size, volume step/min/max, price precision and instrument-specific calculation mode. Include expected costs and conservative slippage assumptions. If any required metadata is absent or stale, reject.

Candidate initial demo settings, configurable and subject to validation:
- Risk per trade: 0.25% equity.
- Total open risk: 1.0% equity.
- Daily loss cap: 1.5%.
- Maximum drawdown stop: 5%.
- Maximum concurrent positions: 5.
- Minimum planned reward/risk: 1.5.

Do not treat these as universally suitable settings. Agent 8 must calculate actual exposure and enforce all limits atomically.

## 4. Pre-order gate

Immediately before submission verify:
1. Current account is the approved demo account.
2. Kill switch is inactive.
3. Proposal is unexpired and has not been consumed.
4. Agent 8 approval token is valid, unused and bound to exact order payload hash.
5. Market data and quote are fresh.
6. Spread and expected slippage are within limits.
7. Market session permits trading.
8. Symbol is tradable and contract metadata is current.
9. Volume is broker-compliant.
10. SL/TP and minimum stop distance are valid.
11. Margin and free-margin checks pass.
12. No duplicate order exists for the idempotency key.

Use MT5 order_check (or equivalent) before submission.

## 5. Order lifecycle

Track states such as CREATED, RISK_APPROVED, VALIDATED, SUBMITTING, ACCEPTED, PARTIALLY_FILLED, FILLED, REJECTED, CANCELLED, UNKNOWN and RECONCILED. Persist state before and after external side effects.

If submission times out, query orders/deals/positions before retrying. Never assume a timeout means no order was placed.

## 6. Stops and protection

V1 requires a protective stop loss for every position. Validate that the broker accepted the stop. If protection cannot be confirmed, initiate the documented emergency procedure and alert the operator. Do not silently leave an unprotected position.

## 7. Emergency controls

Dashboard and backend must expose:
- Disable new entries.
- Cancel eligible pending orders.
- Request safe shutdown.
- Emergency stop that blocks all new order submissions.
- Clear status showing whether open positions remain.

The emergency stop must not falsely imply that open positions have been closed. Closing positions is a separate explicit operation with confirmation and audit record.

## 8. Audit and reconciliation

Record proposal, approval, request, broker response, ticket, fills, costs, stop updates and reconciliation. Reconcile internal state with MT5 at startup, periodically and after uncertain responses. Alert on discrepancies.

## 9. Operational disclaimers

This system is an experimental software platform. Backtest and demo results do not establish future profitability. No live trading capability is permitted in v1.

## 10. Master Supervisor authority boundary

The Master Supervisor is advisory only. Its pre-outcome review may flag data, forecast or decision concerns before Agent 8 evaluates a proposal, but it cannot approve/reject risk, size a position, issue/consume approval tokens, place/modify/cancel/close orders, alter risk limits or bypass the existing gates. Agent 8 remains the deterministic risk authority and Agent 7 remains the only order submitter. The supervisor is outside the execution critical path and cannot weaken fail-closed behavior.

During interim ChatGPT-assisted operation, the operator independently verifies current quotes and broker constraints and manually submits any demo order in MT5. ChatGPT does not execute orders or interact with the MT5 UI. See [Master Supervisor & Interim Assisted-Trading Specification](MASTER_SUPERVISOR_AND_ASSISTED_MODE.md).


## Pending-order safety

Agent 8 includes pending MT5 orders in its account snapshot. Until pending-order exposure is explicitly modelled by the risk engine, any pending order blocks a new entry with `pending_orders_present`. This is intentionally conservative: the risk engine must not treat a pending broker order as if it did not exist.


The account-state builder requires the caller to supply the complete pending-order snapshot from MT5 (`client.orders()`), including an empty tuple when there are no pending orders. Omitting this input is a programming error rather than an implicit assumption that no pending orders exist.
