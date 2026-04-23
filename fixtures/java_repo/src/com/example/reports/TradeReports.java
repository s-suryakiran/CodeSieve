package com.example.reports;

import com.example.Trade;
import java.math.BigDecimal;
import java.util.List;

/**
 * Reporting utilities. Mentions "trade" in almost every line, which is
 * the exact kind of file naive semantic search would pull in. The
 * dependency graph should exclude it when editing TradeProcessor since
 * TradeProcessor doesn't call any method in this class.
 */
public class TradeReports {

    public BigDecimal totalNotional(List<Trade> trades) {
        BigDecimal total = BigDecimal.ZERO;
        for (Trade t : trades) {
            total = total.add(t.quantity().multiply(t.price()));
        }
        return total;
    }

    public BigDecimal averagePrice(List<Trade> trades) {
        if (trades.isEmpty()) return BigDecimal.ZERO;
        BigDecimal sum = BigDecimal.ZERO;
        for (Trade t : trades) sum = sum.add(t.price());
        return sum.divide(BigDecimal.valueOf(trades.size()));
    }

    public long distinctSymbols(List<Trade> trades) {
        return trades.stream().map(Trade::symbol).distinct().count();
    }
}
