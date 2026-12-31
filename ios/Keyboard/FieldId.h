#import <UIKit/UIKit.h>

/// Which text field has the cursor. While a keyboard comes or goes UIKit can throw at this question
/// instead of saying that it does not know, and Swift could not catch that.
NSUUID *_Nullable LocalFlowFieldId(id<UITextDocumentProxy> _Nonnull proxy);
