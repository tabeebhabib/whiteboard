import AppKit
for (n, px) in [("16x16",16),("16x16@2x",32),("32x32",32),("32x32@2x",64),("128x128",128),("128x128@2x",256),("256x256",256),("256x256@2x",512),("512x512",512),("512x512@2x",1024)] {
    let r = NSBitmapImageRep(bitmapDataPlanes: nil, pixelsWide: px, pixelsHigh: px, bitsPerSample: 8, samplesPerPixel: 4, hasAlpha: true, isPlanar: false, colorSpaceName: .deviceRGB, bytesPerRow: 0, bitsPerPixel: 0)!
    NSGraphicsContext.saveGraphicsState(); NSGraphicsContext.current = NSGraphicsContext(bitmapImageRep: r)
    let t = NSAffineTransform(); t.scale(by: CGFloat(px) / 1024); t.concat()
    NSColor(red: 0.07, green: 0.44, blue: 0.36, alpha: 1).setFill(); NSBezierPath(roundedRect: NSRect(x: 100, y: 100, width: 824, height: 824), xRadius: 185, yRadius: 185).fill()
    NSColor(red: 0.99, green: 1, blue: 0.99, alpha: 1).setFill(); NSBezierPath(roundedRect: NSRect(x: 205, y: 285, width: 614, height: 454), xRadius: 44, yRadius: 44).fill()
    let p = NSBezierPath(); p.lineWidth = 46; p.lineCapStyle = .round; p.lineJoinStyle = .round
    p.move(to: NSPoint(x: 300, y: 430)); p.curve(to: NSPoint(x: 500, y: 520), controlPoint1: NSPoint(x: 360, y: 720), controlPoint2: NSPoint(x: 450, y: 700)); p.curve(to: NSPoint(x: 722, y: 600), controlPoint1: NSPoint(x: 550, y: 330), controlPoint2: NSPoint(x: 650, y: 380))
    NSColor(red: 0.82, green: 0.2, blue: 0.17, alpha: 1).setStroke(); p.stroke()
    NSGraphicsContext.restoreGraphicsState()
    try! r.representation(using: .png, properties: [:])!.write(to: URL(fileURLWithPath: CommandLine.arguments[1] + "/icon_\(n).png"))
}
