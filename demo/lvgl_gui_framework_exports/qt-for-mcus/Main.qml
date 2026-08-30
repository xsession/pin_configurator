// Generated Qt Quick / Qt for MCUs starter view.
import QtQuick 2.15
import QtQuick.Controls 2.15

Rectangle {
    width: 320
    height: 240
    color: "#0f172a"
    Rectangle { x: 12; y: 12; width: 180; height: 30; color: "#0f172a"; radius: 0; Text { anchors.centerIn: parent; text: "Controller"; color: "#ffffff" } }
    Button { x: 16; y: 56; width: 100; height: 40; text: "Start" }
    Switch { x: 132; y: 56; width: 120; height: 40; checked: true; text: "Enable: ON" }
    ProgressBar { x: 16; y: 116; width: 220; height: 26; value: 42; from: 0; to: 100 }
    Rectangle { x: 16; y: 158; width: 150; height: 36; color: "#312e81"; radius: 8; Text { anchors.centerIn: parent; text: "Mode"; color: "#ffffff" } }
}