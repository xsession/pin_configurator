// Auto-generated from Pin Configurator CHSM editor.
export class TrafficLightController {
  constructor(hooks = {}) {
    this.state = "idle";
    this.hooks = hooks;
    this.transitions = [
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
];
  }

  dispatch(event) {
    for (const transition of this.transitions) {
      const sources = transition.sources || [transition.source];
      if (!sources.includes(this.state) || transition.event !== event) continue;
      if (transition.guard && this.hooks[transition.guard] && !this.hooks[transition.guard]()) continue;
      if (transition.action && this.hooks[transition.action]) this.hooks[transition.action]();
      if (!transition.internal) this.state = transition.target;
      return true;
    }
    return false;
  }
}
