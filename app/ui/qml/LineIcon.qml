import QtQuick

Canvas {
    id: icon
    property string kind: ""
    property color ink: Theme.ink
    implicitWidth: 17
    implicitHeight: 17
    onKindChanged: requestPaint()
    onInkChanged: requestPaint()
    onPaint: {
        const ctx = getContext("2d")
        ctx.reset()
        ctx.scale(width / 20, height / 20)
        ctx.strokeStyle = ink
        ctx.lineWidth = 1.55
        ctx.lineCap = "round"
        ctx.lineJoin = "round"
        ctx.beginPath()
        if (kind === "play") {
            ctx.moveTo(5, 3); ctx.lineTo(16, 10); ctx.lineTo(5, 17); ctx.closePath()
        } else if (kind === "image") {
            ctx.roundedRect(2.5, 4, 15, 12, 2, 2)
            ctx.moveTo(3, 14); ctx.lineTo(7, 10); ctx.lineTo(10, 13); ctx.lineTo(13, 9); ctx.lineTo(17, 13)
            ctx.moveTo(14, 7); ctx.lineTo(14.15, 7)
        } else if (kind === "list") {
            ctx.roundedRect(3, 2.5, 14, 15, 2, 2)
            for (const y of [6.5, 10, 13.5]) {
                ctx.moveTo(6, y); ctx.lineTo(6.1, y)
                ctx.moveTo(9, y); ctx.lineTo(14, y)
            }
        } else if (kind === "remove") {
            ctx.arc(10, 10, 8, 0, 2 * Math.PI)
            ctx.moveTo(5.5, 10); ctx.lineTo(14.5, 10)
        } else if (kind === "plus") {
            ctx.moveTo(10, 3); ctx.lineTo(10, 17)
            ctx.moveTo(3, 10); ctx.lineTo(17, 10)
        } else if (kind === "edit") {
            ctx.moveTo(3, 13); ctx.lineTo(13.5, 2.5); ctx.lineTo(17.5, 6.5)
            ctx.lineTo(7, 17); ctx.lineTo(2, 18); ctx.closePath()
            ctx.moveTo(11.5, 4.5); ctx.lineTo(15.5, 8.5)
        } else if (kind === "folder") {
            ctx.moveTo(2, 16); ctx.lineTo(2, 4); ctx.lineTo(8, 4); ctx.lineTo(10, 6)
            ctx.lineTo(18, 6); ctx.lineTo(18, 16); ctx.closePath()
            ctx.moveTo(2, 8.5); ctx.lineTo(18, 8.5)
        } else if (kind === "settings") {
            ctx.arc(10, 10, 2.5, 0, 2 * Math.PI)
            ctx.moveTo(17, 10)
            ctx.arc(10, 10, 7, 0, 2 * Math.PI)
            for (let step = 0; step < 8; step++) {
                const angle = step * Math.PI / 4
                ctx.moveTo(10 + 7 * Math.cos(angle), 10 + 7 * Math.sin(angle))
                ctx.lineTo(10 + 8.7 * Math.cos(angle), 10 + 8.7 * Math.sin(angle))
            }
        }
        ctx.stroke()
    }
}
