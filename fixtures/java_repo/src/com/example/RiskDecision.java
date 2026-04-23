package com.example;

public class RiskDecision {
    private final boolean blocked;
    private final String reason;

    public RiskDecision(boolean blocked, String reason) {
        this.blocked = blocked;
        this.reason = reason;
    }

    public static RiskDecision accept() {
        return new RiskDecision(false, "");
    }

    public static RiskDecision block(String reason) {
        return new RiskDecision(true, reason);
    }

    public boolean isBlocked() { return blocked; }
    public String reason() { return reason; }
}
