package com.example;

import java.math.BigDecimal;
import java.time.Instant;

public class Trade {
    private final String id;
    private final String symbol;
    private final BigDecimal quantity;
    private final BigDecimal price;
    private final Instant occurredAt;

    public Trade(String id, String symbol, BigDecimal quantity,
                 BigDecimal price, Instant occurredAt) {
        this.id = id;
        this.symbol = symbol;
        this.quantity = quantity;
        this.price = price;
        this.occurredAt = occurredAt;
    }

    public String id() { return id; }
    public String symbol() { return symbol; }
    public BigDecimal quantity() { return quantity; }
    public BigDecimal price() { return price; }
    public Instant occurredAt() { return occurredAt; }
}
