#import <UIKit/UIKit.h>

NS_ASSUME_NONNULL_BEGIN

/// What UIKit knows about the text field. While a keyboard comes or goes it can throw at every one of these
/// questions instead of answering, and Swift could not catch that: the keyboard would be gone.
@interface FieldFacts : NSObject
/// False when UIKit threw. Then the rest is what a plain text field would say.
@property (readonly) BOOL known;
@property (readonly, nullable) NSUUID *identifier;
@property (readonly, nullable) NSString *before;
@property (readonly, nullable) NSString *after;
@property (readonly) BOOL hasText;
@property (readonly) UIKeyboardType keyboardType;
@property (readonly) UIReturnKeyType returnKeyType;
@property (readonly) UIKeyboardAppearance appearance;
@property (readonly) UITextAutocapitalizationType capitals;
@property (readonly) BOOL enterNeedsText;

+ (instancetype)of:(id<UITextDocumentProxy>)proxy;
/// These do nothing when UIKit throws.
+ (void)insert:(NSString *)text into:(id<UITextDocumentProxy>)proxy;
+ (void)deleteIn:(id<UITextDocumentProxy>)proxy;
+ (void)move:(NSInteger)characters in:(id<UITextDocumentProxy>)proxy;
@end

NS_ASSUME_NONNULL_END
