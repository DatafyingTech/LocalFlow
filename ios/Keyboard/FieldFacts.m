#import "FieldFacts.h"

@implementation FieldFacts

+ (instancetype)of:(id<UITextDocumentProxy>)proxy {
    FieldFacts *facts = [self new];
    @try {
        [facts readFrom:proxy];
        facts->_known = YES;
    } @catch (NSException *problem) {
        facts = [self new];
    }
    return facts;
}

- (instancetype)init {
    self = [super init];
    _capitals = UITextAutocapitalizationTypeSentences;
    return self;
}

- (void)readFrom:(id<UITextDocumentProxy>)proxy {
    _identifier = proxy.documentIdentifier;
    _before = proxy.documentContextBeforeInput;
    _after = proxy.documentContextAfterInput;
    _hasText = proxy.hasText;
    if ([proxy respondsToSelector:@selector(keyboardType)]) _keyboardType = proxy.keyboardType;
    if ([proxy respondsToSelector:@selector(returnKeyType)]) _returnKeyType = proxy.returnKeyType;
    if ([proxy respondsToSelector:@selector(keyboardAppearance)]) _appearance = proxy.keyboardAppearance;
    if ([proxy respondsToSelector:@selector(autocapitalizationType)]) _capitals = proxy.autocapitalizationType;
    if ([proxy respondsToSelector:@selector(enablesReturnKeyAutomatically)]) _enterNeedsText = proxy.enablesReturnKeyAutomatically;
}

+ (void)insert:(NSString *)text into:(id<UITextDocumentProxy>)proxy {
    @try { [proxy insertText:text]; } @catch (NSException *problem) {}
}

+ (void)deleteIn:(id<UITextDocumentProxy>)proxy {
    @try { [proxy deleteBackward]; } @catch (NSException *problem) {}
}

+ (void)move:(NSInteger)characters in:(id<UITextDocumentProxy>)proxy {
    @try { [proxy adjustTextPositionByCharacterOffset:characters]; } @catch (NSException *problem) {}
}

@end
