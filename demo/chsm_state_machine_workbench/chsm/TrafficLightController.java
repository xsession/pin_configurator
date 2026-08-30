public final class TrafficLightController {
    public enum State { STATE_IDLE, STATE_ACTIVE, STATE_GREEN, STATE_YELLOW, STATE_RED }
    public enum Event { EVT_START, EVT_STOP, EVT_TIMER }
    private State state = State.STATE_IDLE;

    public State state() { return state; }

    public boolean dispatch(Event event) {
        if ((state == State.STATE_IDLE) && event == Event.EVT_START) { state = State.STATE_GREEN; return true; }
        if ((state == State.STATE_GREEN) && event == Event.EVT_TIMER) { state = State.STATE_YELLOW; return true; }
        if ((state == State.STATE_YELLOW) && event == Event.EVT_TIMER) { state = State.STATE_RED; return true; }
        if ((state == State.STATE_RED) && event == Event.EVT_TIMER) { state = State.STATE_GREEN; return true; }
        if ((state == State.STATE_ACTIVE || state == State.STATE_GREEN || state == State.STATE_RED || state == State.STATE_YELLOW) && event == Event.EVT_STOP) { state = State.STATE_IDLE; return true; }
        return false;
    }
}
