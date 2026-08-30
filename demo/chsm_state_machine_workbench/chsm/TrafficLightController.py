# Auto-generated from Pin Configurator CHSM editor.

class TrafficLightController:
    STATES = [
    "idle",
    "active",
    "green",
    "yellow",
    "red"
]
    TRANSITIONS = [
    {
        "id": "t_start",
        "source": "idle",
        "target": "green",
        "event": "START",
        "guard": "",
        "action": "start_timer",
        "internal": false,
        "defer": false,
        "notes": "",
        "sources": [
            "idle"
        ]
    },
    {
        "id": "t_next_green",
        "source": "green",
        "target": "yellow",
        "event": "TIMER",
        "guard": "timer_elapsed",
        "action": "set_yellow",
        "internal": false,
        "defer": false,
        "notes": "",
        "sources": [
            "green"
        ]
    },
    {
        "id": "t_next_yellow",
        "source": "yellow",
        "target": "red",
        "event": "TIMER",
        "guard": "timer_elapsed",
        "action": "set_red",
        "internal": false,
        "defer": false,
        "notes": "",
        "sources": [
            "yellow"
        ]
    },
    {
        "id": "t_next_red",
        "source": "red",
        "target": "green",
        "event": "TIMER",
        "guard": "timer_elapsed",
        "action": "set_green",
        "internal": false,
        "defer": false,
        "notes": "",
        "sources": [
            "red"
        ]
    },
    {
        "id": "t_stop",
        "source": "active",
        "target": "idle",
        "event": "STOP",
        "guard": "",
        "action": "stop_timer",
        "internal": false,
        "defer": false,
        "notes": "",
        "sources": [
            "active",
            "green",
            "red",
            "yellow"
        ]
    }
]

    def __init__(self):
        self.state = 'idle'

    def dispatch(self, event, hooks=None):
        hooks = hooks or {}
        for transition in self.TRANSITIONS:
            if self.state not in transition.get('sources', [transition.get('source')]) or transition['event'] != event:
                continue
            guard = transition.get('guard')
            if guard and not hooks.get(guard, lambda: True)():
                continue
            action = transition.get('action')
            if action:
                hooks.get(action, lambda: None)()
            if not transition.get('internal'):
                self.state = transition['target']
            return True
        return False
