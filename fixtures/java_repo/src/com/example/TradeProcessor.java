package com.example;

import com.example.validation.TradeValidator;
import com.example.validation.ValidationException;
import com.example.risk.RiskEngine;
import com.example.booking.BookingService;
import com.example.events.EventPublisher;

import java.math.BigDecimal;
import java.time.Instant;
import java.util.List;

/**
 * Owns the end-to-end path for processing an incoming trade:
 *   validate -> run risk -> book -> emit event.
 *
 * Instances are thread-safe provided the injected collaborators are.
 */
public class TradeProcessor {

    private final TradeValidator validator;
    private final RiskEngine risk;
    private final BookingService booking;
    private final EventPublisher events;

    public TradeProcessor(TradeValidator validator, RiskEngine risk,
                          BookingService booking, EventPublisher events) {
        this.validator = validator;
        this.risk = risk;
        this.booking = booking;
        this.events = events;
    }

    /**
     * Process a single trade. Returns the booking id on success.
     * This is the current focal method.
     */
    public String process(Trade trade) throws ValidationException {
        validator.validate(trade);

        RiskDecision decision = risk.evaluate(trade);
        if (decision.isBlocked()) {
            events.publish("trade.blocked", trade.id());
            throw new ValidationException("risk block: " + decision.reason());
        }

        String bookingId = booking.book(trade);

        events.publish("trade.booked", bookingId);
        return bookingId;
    }

    /**
     * Batch variant. Stops on the first failure.
     */
    public List<String> processBatch(List<Trade> trades) throws ValidationException {
        java.util.ArrayList<String> ids = new java.util.ArrayList<>();
        for (Trade t : trades) {
            ids.add(process(t));
        }
        return ids;
    }

    /**
     * Cancel a previously-booked trade.
     */
    public void cancel(String bookingId) {
        booking.cancel(bookingId);
        events.publish("trade.cancelled", bookingId);
    }
}
