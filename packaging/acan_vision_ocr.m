#import <AppKit/AppKit.h>
#import <Foundation/Foundation.h>
#import <Vision/Vision.h>


static void write_stderr(NSString *message) {
    NSData *data = [[message stringByAppendingString:@"\n"] dataUsingEncoding:NSUTF8StringEncoding];
    [[NSFileHandle fileHandleWithStandardError] writeData:data];
}


int main(int argc, const char *argv[]) {
    @autoreleasepool {
        if (argc != 2) {
            write_stderr(@"usage: acan-vision-ocr <image>");
            return 64;
        }

        NSString *imagePath = [NSString stringWithUTF8String:argv[1]];
        NSImage *image = [[NSImage alloc] initWithContentsOfFile:imagePath];
        if (image == nil) {
            write_stderr(@"unable to read image");
            return 66;
        }

        NSRect imageRect = NSMakeRect(0, 0, image.size.width, image.size.height);
        CGImageRef cgImage = [image CGImageForProposedRect:&imageRect context:nil hints:nil];
        if (cgImage == nil) {
            write_stderr(@"unable to decode image");
            return 65;
        }

        VNRecognizeTextRequest *request = [[VNRecognizeTextRequest alloc] init];
        request.recognitionLevel = VNRequestTextRecognitionLevelAccurate;
        request.recognitionLanguages = @[@"zh-Hans", @"en-US"];
        request.usesLanguageCorrection = YES;

        VNImageRequestHandler *handler = [[VNImageRequestHandler alloc] initWithCGImage:cgImage options:@{}];
        NSError *error = nil;
        if (![handler performRequests:@[request] error:&error]) {
            write_stderr([NSString stringWithFormat:@"Vision OCR failed: %@", error.localizedDescription]);
            return 1;
        }

        NSFileHandle *stdoutHandle = [NSFileHandle fileHandleWithStandardOutput];
        for (VNRecognizedTextObservation *observation in request.results) {
            VNRecognizedText *candidate = [[observation topCandidates:1] firstObject];
            if (candidate == nil) {
                continue;
            }
            NSData *line = [[candidate.string stringByAppendingString:@"\n"] dataUsingEncoding:NSUTF8StringEncoding];
            [stdoutHandle writeData:line];
        }
    }
    return 0;
}
