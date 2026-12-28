// Draw the app icon at build time. No external artwork or fonts.
import AppKit
let target = URL(fileURLWithPath:CommandLine.arguments[1])
for dimension in [16,32,128,256,512] {
    for scale in 1...2 {
        let n = dimension * scale
        let rep = NSBitmapImageRep(bitmapDataPlanes:nil,pixelsWide:n,pixelsHigh:n,bitsPerSample:8,
                                  samplesPerPixel:4,hasAlpha:true,isPlanar:false,colorSpaceName:.deviceRGB,
                                  bytesPerRow:0,bitsPerPixel:0)!
        NSGraphicsContext.current = NSGraphicsContext(bitmapImageRep:rep)
        let transform = NSAffineTransform()
        transform.scale(by:Double(n)/1024)
        transform.concat()
        func color(_ r:Double,_ g:Double,_ b:Double) -> NSColor {
            NSColor(srgbRed:r/255,green:g/255,blue:b/255,alpha:1)
        }
        let bounds = NSRect(x:0,y:0,width:1024,height:1024)
        NSGradient(starting:color(224,204,255),ending:color(147,118,239))!.draw(in:bounds,angle:-68)
        let ink=color(48,47,99)
        let card=NSBezierPath(roundedRect:NSRect(x:189,y:204,width:554,height:645),xRadius:65,yRadius:65)
        NSColor.white.setFill()
        card.fill()
        ink.setStroke()
        card.lineWidth=29
        card.stroke()
        func line(_ points:[NSPoint],_ width:CGFloat,_ stroke:NSColor){
            let path=NSBezierPath()
            path.lineCapStyle = .round
            path.lineJoinStyle = .round
            path.move(to:points[0])
            for point in points.dropFirst() { path.line(to:point) }
            path.lineWidth=width
            stroke.setStroke()
            path.stroke()
        }
        line([NSPoint(x:292,y:555),NSPoint(x:292,y:726),NSPoint(x:380,y:619),NSPoint(x:467,y:726),NSPoint(x:467,y:555)],43,ink)
        line([NSPoint(x:596,y:730),NSPoint(x:596,y:565)],38,ink)
        line([NSPoint(x:539,y:611),NSPoint(x:596,y:554),NSPoint(x:653,y:611)],38,ink)
        line([NSPoint(x:286,y:444),NSPoint(x:388,y:444)],28,color(160,152,205))
        line([NSPoint(x:286,y:348),NSPoint(x:351,y:348)],28,color(160,152,205))
        let bubble=NSBezierPath(roundedRect:NSRect(x:402,y:181,width:465,height:312),xRadius:106,yRadius:106)
        let tail=NSBezierPath()
        tail.move(to:NSPoint(x:684,y:222))
        tail.line(to:NSPoint(x:823,y:99))
        tail.line(to:NSPoint(x:806,y:259))
        tail.close()
        ink.setFill()
        bubble.fill()
        tail.fill()
        NSColor.white.setFill()
        for x in [514,634,754] {
            NSBezierPath(ovalIn:NSRect(x:x-28,y:309,width:56,height:56)).fill()
        }
        NSGraphicsContext.current=nil
        let suffix=scale == 2 ? "@2x" : ""
        let file="icon_\(dimension)x\(dimension)\(suffix).png"
        try rep.representation(using:.png,properties:[:])!.write(to:target.appendingPathComponent(file))
    }
}
