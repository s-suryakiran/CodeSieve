package com.example.risk;

import com.example.Trade;
import com.example.RiskDecision;

import java.math.BigDecimal;

/**
 * Decides whether a trade should be allowed through.
 *
 * The real implementation consults position limits, Value-at-Risk, and
 * per-desk policies; this demo version just checks a notional cap.
 */
public class RiskEngine {

    private static final BigDecimal NOTIONAL_CAP = new BigDecimal("1000000");

    public RiskDecision evaluate(Trade trade) {
        BigDecimal notional = trade.quantity().multiply(trade.price());
        if (notional.compareTo(NOTIONAL_CAP) > 0) {
            return RiskDecision.block("notional exceeds cap");
        }
        if (isRestrictedSymbol(trade.symbol())) {
            return RiskDecision.block("restricted symbol");
        }
        return RiskDecision.accept();
    }

    private boolean isRestrictedSymbol(String symbol) {
        return "RESTRICTED".equals(symbol);
    }

    public BigDecimal notionalCap() {
        return NOTIONAL_CAP;
    }
}
