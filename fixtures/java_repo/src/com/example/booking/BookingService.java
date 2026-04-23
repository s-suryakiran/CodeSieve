package com.example.booking;

import com.example.Trade;
import java.util.UUID;
import java.util.concurrent.ConcurrentHashMap;

/** Persists trades to a booking ledger and issues confirmation ids. */
public class BookingService {

    private final ConcurrentHashMap<String, Trade> book = new ConcurrentHashMap<>();

    public String book(Trade trade) {
        String bookingId = "bk_" + UUID.randomUUID().toString().substring(0, 8);
        book.put(bookingId, trade);
        return bookingId;
    }

    public void cancel(String bookingId) {
        book.remove(bookingId);
    }

    public Trade lookup(String bookingId) {
        return book.get(bookingId);
    }

    public int size() {
        return book.size();
    }
}
