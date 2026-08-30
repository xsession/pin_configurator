import QtQuick 2.15
import QtQuick.Controls 2.15

Rectangle {
    width: 320
    height: 240
    color: "#0f172a"
    Button { x: 16; y: 56; width: 100; height: 40; text: "Start" }
    Switch { x: 132; y: 56; width: 120; height: 40; checked: true; text: "Enable" }
}
