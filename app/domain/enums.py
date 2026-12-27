"""Stable domain enumerations."""

from enum import StrEnum


class AgentId(StrEnum):
    AGENT_01_MARKET_DATA = "agent_01_market_data"
    AGENT_02_QUANT_ANALYSIS = "agent_02_quant_analysis"
    AGENT_03_NEWS_COLLECTOR = "agent_03_news_collector"
    AGENT_04_NEWS_INTELLIGENCE = "agent_04_news_intelligence"
    AGENT_05_FORECASTING = "agent_05_forecasting"
    AGENT_06_DECISION = "agent_06_decision"
    AGENT_07_EXECUTION = "agent_07_execution"
    AGENT_08_RISK_PORTFOLIO = "agent_08_risk_portfolio"
    AGENT_09_RESEARCH_LEARNING = "agent_09_research_learning"
    AGENT_10_TESTING_EVALUATION = "agent_10_testing_evaluation"
    MASTER_SUPERVISOR = "master_supervisor"
    OPERATOR_ASSISTED_ANALYST = "operator_assisted_analyst"


class DecisionAction(StrEnum):
    BUY = "BUY"
    SELL = "SELL"
    HOLD = "HOLD"
    NO_TRADE = "NO_TRADE"


class TradeMode(StrEnum):
    DEMO = "demo"
    LIVE = "live"
    UNKNOWN = "unknown"


class AccountTradeMode(StrEnum):
    DEMO = "demo"
    REAL = "real"
    CONTEST = "contest"
    UNKNOWN = "unknown"


class Timeframe(StrEnum):
    M1 = "M1"
    M5 = "M5"
    M15 = "M15"
    M30 = "M30"
    H1 = "H1"
    H4 = "H4"
    D1 = "D1"
    W1 = "W1"


class CycleState(StrEnum):
    IDLE = "IDLE"
    DATA_CHECK = "DATA_CHECK"
    ANALYSIS = "ANALYSIS"
    FORECAST = "FORECAST"
    DECISION = "DECISION"
    SUPERVISOR_REVIEW = "SUPERVISOR_REVIEW"
    RISK_CHECK = "RISK_CHECK"
    EXECUTION_CHECK = "EXECUTION_CHECK"
    SUBMITTED = "SUBMITTED"
    RECONCILIATION = "RECONCILIATION"
    COMPLETE = "COMPLETE"
    ABORTED_NO_TRADE = "ABORTED_NO_TRADE"
    HALTED = "HALTED"


class CheckpointEvent(StrEnum):
    START_CYCLE = "START_CYCLE"
    DATA_ACCEPTED = "DATA_ACCEPTED"
    ANALYSIS_COMPLETED = "ANALYSIS_COMPLETED"
    FORECAST_COMPLETED = "FORECAST_COMPLETED"
    DECISION_RECORDED = "DECISION_RECORDED"
    SUPERVISOR_REVIEWED = "SUPERVISOR_REVIEWED"
    RISK_APPROVED = "RISK_APPROVED"
    ORDER_SUBMITTED = "ORDER_SUBMITTED"
    RECONCILED = "RECONCILED"
    NO_TRADE = "NO_TRADE"
    SAFETY_HALT = "SAFETY_HALT"
