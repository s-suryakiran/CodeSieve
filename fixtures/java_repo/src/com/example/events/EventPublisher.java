package com.example.events;

import java.util.ArrayList;
import java.util.List;
import java.util.function.BiConsumer;

/** Minimal in-process event bus. */
public class EventPublisher {

    private final List<BiConsumer<String, Object>> subscribers = new ArrayList<>();

    public void subscribe(BiConsumer<String, Object> handler) {
        subscribers.add(handler);
    }

    public void publish(String topic, Object payload) {
        for (BiConsumer<String, Object> s : subscribers) {
            try {
                s.accept(topic, payload);
            } catch (Exception e) {
                // swallow — subscribers must not break the producer
            }
        }
    }
}
