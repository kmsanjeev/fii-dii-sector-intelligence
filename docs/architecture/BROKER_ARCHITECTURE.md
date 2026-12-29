# BROKER ARCHITECTURE

## Project

FII/DII Capital Flow Intelligence Platform

---

# Purpose

This document defines the execution architecture of the platform.

The Broker Layer connects market intelligence, portfolio intelligence, and AI recommendations with actual trade execution.

The execution layer is intentionally separated from intelligence generation.

This ensures:

* Intelligence remains independent
* Execution remains optional
* Risk remains controllable

---

# Architecture Philosophy

## Principle 1

Intelligence First

The platform exists to generate intelligence.

Execution is a secondary capability.

---

## Principle 2

Human Approval Required

No trade shall be executed automatically without explicit authorization.

---

## Principle 3

Execution Must Be Auditable

Every order, modification, and cancellation must be logged.

---

## Principle 4

Risk Before Execution

Risk validation occurs before any order reaches the broker.

---

## Principle 5

Broker Independence

The platform should support multiple brokers through a unified abstraction layer.

---

# High-Level Architecture

```text
Market Intelligence
        ↓
Portfolio Intelligence
        ↓
Risk Engine
        ↓
Execution Engine
        ↓
Broker Adapter Layer
        ↓
Broker API
```

---

# Execution Layer

## Purpose

Convert actionable intelligence into executable trade instructions.

---

## Responsibilities

Order Creation

Order Validation

Order Routing

Order Tracking

Execution Reporting

Portfolio Synchronization

---

# Broker Adapter Layer

## Purpose

Provide a standardized interface to multiple brokers.

---

## Supported Brokers

### Phase 1

Zerodha

Dhan

Upstox

Angel One

Fyers

---

### Future

Interactive Brokers

ICICI Direct

Kotak Neo

Motilal Oswal

Groww

---

# Adapter Design

Every broker adapter must implement:

```python
authenticate()

get_positions()

get_holdings()

place_order()

modify_order()

cancel_order()

get_order_status()

get_funds()

logout()
```

---

# Order Lifecycle

```text
Signal
    ↓
Portfolio Review
    ↓
Risk Validation
    ↓
Order Draft
    ↓
User Approval
    ↓
Broker Submission
    ↓
Execution
    ↓
Portfolio Update
```

---

# Order Types

## Equity

Market Order

Limit Order

Stop Loss Order

Stop Loss Market

---

## F&O

Futures Orders

Options Orders

Spread Orders

Hedge Orders

---

# Portfolio Architecture

## Purpose

Maintain synchronized portfolio information.

---

## Components

Holdings

Positions

Orders

Funds

PnL

Allocation

Exposure

---

# Portfolio Synchronization

## Frequency

### Market Hours

Every 1-5 Minutes

---

### After Market Hours

Full Reconciliation

---

# Risk Management Layer

## Purpose

Prevent excessive risk.

---

# Risk Controls

## Position Sizing

Maximum allocation per stock.

---

## Sector Exposure

Maximum sector concentration.

---

## Theme Exposure

Maximum theme concentration.

---

## Portfolio Exposure

Maximum deployed capital.

---

## Drawdown Controls

Daily

Weekly

Monthly

---

## Derivatives Controls

Futures Exposure

Options Exposure

Leverage Controls

---

# AI Assisted Execution

## Purpose

Provide decision support.

---

## AI Responsibilities

Explain Trade

Explain Risk

Explain Exposure

Explain Position Size

Explain Sector Impact

---

## AI Restrictions

AI may recommend.

AI may explain.

AI may not execute without authorization.

---

# Trade Journal Architecture

## Purpose

Maintain execution history.

---

## Data Stored

Trade Date

Symbol

Order Type

Quantity

Price

Reason

Strategy

Outcome

Notes

---

# Strategy Layer

## Future Module

Allow strategy-based execution.

---

## Examples

Sector Rotation Strategy

Theme Rotation Strategy

Accumulation Strategy

Momentum Strategy

Portfolio Rebalancing Strategy

---

# Alert Architecture

## Examples

Entry Opportunity

Exit Opportunity

Stop Loss Trigger

Target Achieved

Risk Breach

Portfolio Concentration Alert

---

# Broker Security

## Requirements

Encrypted Credentials

Token Management

Session Management

Audit Logs

Access Control

---

# User Roles

## Research User

Research only.

No execution rights.

---

## Investor User

Portfolio access.

Manual execution.

---

## Trader User

Advanced execution.

Advanced risk controls.

---

## Administrator

Full platform access.

---

# Mobile Execution

## Phase 1

View Only

---

## Phase 2

Order Approval

---

## Phase 3

Full Execution

---

# Compliance Framework

## Requirements

Complete Audit Trail

Execution Logs

Portfolio Logs

Risk Logs

Strategy Logs

---

# Future Enhancements

Broker Marketplace

Multi-Broker Routing

Advanced Order Types

Basket Orders

Portfolio Rebalancing

AI Assisted Trade Management

Voice Based Execution

---

# Relationship With Other Modules

```text
Institutional Intelligence
        ↓
Sector Intelligence
        ↓
Theme Intelligence
        ↓
Stock Intelligence
        ↓
Fundamental Intelligence
        ↓
Portfolio Intelligence
        ↓
Risk Engine
        ↓
Broker Layer
```

---

# Long-Term Vision

Create a broker-independent execution ecosystem where users can:

Discover Opportunities

Understand Opportunities

Validate Opportunities

Manage Risk

Execute Trades

Monitor Performance

within a single unified platform.

The broker layer should remain the final step of the intelligence pipeline and never the primary focus of the platform.


---

# Current Read-Only Implementation (2026-12-28)

The execution blueprint above remains the long-term architecture; the live broker layer is
currently **read-only** (order/modify/cancel/alert tools are blocked at provider level).

## Provider coverage

- **8 official hosted MCPs:** Dhan, Zerodha Kite, HDFC Sky, Groww, Upstox, INDmoney,
  Kotak Neo, Motilal Oswal.
- **3 official Open APIs:** Angel One SmartAPI, ICICI Securities Breeze, Paytm Money.
- **CSV-only fallback:** SBIcap Securities (no public API/MCP); manual ledger/CSV import
  reachable from Portfolio Dashboard via `Open manual ledger`.

## Multi-account identity

- Immutable `account_key`: primary/legacy account uses the provider key (`dhan`,
  `hdfc-sky`, `angel-one`, ...); additional accounts use `provider-<SHORTCODE>`.
- Mutable `short_code` (2-6 uppercase letters/numbers, unique per broker) + optional
  `label`; rename does not change account key or snapshots.
- Auth stores are account-keyed in `engines/broker/mcp_broker.py` (encrypted
  `broker_mcp_auth.json`) and `engines/broker/rest_brokers.py` (encrypted
  `broker_api_auth.json`). `RestBrokerAdapter` binds to an `account_key`.
- Pending OAuth/login-link attempts are reused on retry with a fresh link; duplicate
  initials are blocked only against committed accounts.

## Sync & portfolio seam

- `sync_engine` syncs every connected account independently and reports
  `provider` / `account_key` / `short_code`; snapshots are account-keyed
  (`broker_holdings_<account_key>.csv`, `broker_positions_<account_key>.csv`).
- `GET /api/broker/status` returns account-keyed `accounts[]` plus aggregated provider
  summaries; `PATCH/DELETE /api/broker/accounts/{account_key}` rename/disconnect one
  account for both MCP and official API stores.
- `/api/portfolio` merges MCP and REST accounts into independent books; Portfolio UI opens
  on a Dashboard with one gizmo per account in connection order, then one book tab per
  account with a unified Cash/MTF holdings table and independent `F&O POSITIONS` card.
