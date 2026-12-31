#import "FieldId.h"

NSUUID *LocalFlowFieldId(id<UITextDocumentProxy> proxy) {
    @try {
        return proxy.documentIdentifier;
    } @catch (NSException *problem) {
        return nil;
    }
}
