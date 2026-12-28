#import <AppKit/AppKit.h>

// The Dock hosts this plug-in when a pinned app is closed. It has no dependency
// on the main app, the document server or any user-specific configuration.
@interface MDViewPublicDockTile : NSObject <NSDockTilePlugIn>
@end

@implementation MDViewPublicDockTile
- (void)setDockTile:(NSDockTile *)tile {
    if (!tile) return;
    NSBundle *bundle = [NSBundle bundleForClass:self.class];
    NSURL *url = [bundle URLForResource:@"RunningIcon" withExtension:@"png"];
    if (!url) return;
    NSImage *icon = [[NSImage alloc] initWithContentsOfURL:url];
    if (!icon.isValid) return;
    NSImageView *view = [[NSImageView alloc] initWithFrame:(NSRect){NSZeroPoint, tile.size}];
    view.autoresizingMask = NSViewWidthSizable | NSViewHeightSizable;
    view.imageScaling = NSImageScaleProportionallyUpOrDown;
    view.image = icon;
    tile.contentView = view;
    [tile display];
}
@end
