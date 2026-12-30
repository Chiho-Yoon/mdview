// Finder draws the two draggable icons over this bilingual disk image background.
import AppKit

let directory = URL(fileURLWithPath:CommandLine.arguments[1],isDirectory:true)
let width = 640, height = 360

func color(_ rgb:Int) -> NSColor {
    NSColor(srgbRed:CGFloat(rgb >> 16)/255, green:CGFloat((rgb >> 8) & 255)/255, blue:CGFloat(rgb & 255)/255, alpha:1)
}

func label(_ text:String,_ y:CGFloat,_ size:CGFloat,_ weight:NSFont.Weight,_ rgb:Int) {
    let string = NSAttributedString(string:text,attributes:[
        .font:NSFont.systemFont(ofSize:size,weight:weight),.foregroundColor:color(rgb)
    ])
    let box = string.size()
    precondition(box.width <= 610)
    string.draw(at:NSPoint(x:round((CGFloat(width)-box.width)/2),y:round(CGFloat(height)-y-box.height/2)))
}

for scale in [1,2] {
    let bitmap = NSBitmapImageRep(bitmapDataPlanes:nil,pixelsWide:width*scale,pixelsHigh:height*scale,
                                  bitsPerSample:8,samplesPerPixel:4,hasAlpha:true,isPlanar:false,
                                  colorSpaceName:.deviceRGB,bytesPerRow:0,bitsPerPixel:0)!
    bitmap.size = NSSize(width:width,height:height)
    NSGraphicsContext.saveGraphicsState()
    NSGraphicsContext.current = NSGraphicsContext(bitmapImageRep:bitmap)!
    NSGradient(colors:[color(0xE9E7FF),color(0xF8F9FF),color(0xE1F5F1)])!
        .draw(in:NSRect(x:0,y:0,width:width,height:height),angle:20)
    label("Drag MDView Public to Applications",43,24,.bold,0x20253D)
    label("MDView Public을 응용 프로그램 폴더로 드래그하세요.",77,16,.medium,0x414B6B)
    let arrow = NSBezierPath()
    arrow.move(to:NSPoint(x:271,y:186))
    arrow.line(to:NSPoint(x:366,y:186))
    arrow.move(to:NSPoint(x:345,y:207))
    arrow.line(to:NSPoint(x:366,y:186))
    arrow.line(to:NSPoint(x:345,y:165))
    arrow.lineWidth = 8
    arrow.lineJoinStyle = .round
    arrow.lineCapStyle = .round
    color(0x4658D9).setStroke()
    arrow.stroke()
    label("After copying, open MDView Public from Applications.",299,14,.medium,0x394462)
    label("복사가 끝나면 응용 프로그램에서 MDView Public을 여세요.",322,14,.regular,0x475370)
    NSGraphicsContext.restoreGraphicsState()
    let name = scale == 1 ? "Install.png" : "Install@2x.png"
    try bitmap.representation(using:.png,properties:[:])!.write(to:directory.appendingPathComponent(name))
}
