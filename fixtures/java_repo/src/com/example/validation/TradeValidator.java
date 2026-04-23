package com.example.validation;

import com.example.Trade;
import java.math.BigDecimal;

/** Structural validation for incoming trades. */
public class TradeValidator {

    public void validate(Trade trade) throws ValidationException {
        if (trade == null) {
            throw new ValidationException("trade is null");
        }
        if (trade.id() == null || trade.id().isBlank()) {
            throw new ValidationException("missing trade id");
        }
        if (trade.symbol() == null || trade.symbol().isBlank()) {
            throw new ValidationException("missing symbol");
        }
        if (trade.quantity() == null
                || trade.quantity().compareTo(BigDecimal.ZERO) <= 0) {
            throw new ValidationException("non-positive quantity");
        }
        if (trade.price() == null
                || trade.price().compareTo(BigDecimal.ZERO) < 0) {
            throw new ValidationException("negative price");
        }
    }

    public boolean isKnownSymbol(String symbol) {
        return symbol != null && symbol.matches("[A-Z]{1,6}");
    }
}
