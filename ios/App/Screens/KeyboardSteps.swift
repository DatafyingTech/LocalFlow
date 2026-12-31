import SwiftUI

/// How to add the keyboard. Only the user can do that, on a page of the Settings app.
struct KeyboardSteps: View {
    @EnvironmentObject private var model: AppModel
    @Environment(\.dismiss) private var dismiss

    var body: some View {
        ScrollView {
            VStack(alignment: .leading, spacing: 18) {
                Text("Add the LocalFlow keyboard").sized(24, .semibold, like: .title2).foregroundStyle(Look.text).accessibilityAddTraits(.isHeader)
                step(1, "Tap Open Settings below.")
                step(2, "Tap Keyboards. If it is not there, first tap Apps at the very end of the page, then LocalFlow.")
                step(3, "Switch on LocalFlow, then Allow Full Access, and confirm.")
                VStack(spacing: 0) {
                    row("LocalFlow")
                    Divider().overlay(Look.fieldLine)
                    row("Allow Full Access")
                }
                .background(Look.field, in: .rect(cornerRadius: 14))
                .overlay { RoundedRectangle(cornerRadius: 14).stroke(Look.fieldLine) }
                .accessibilityHidden(true)
                step(4, "Come back here. In a text field, hold the globe key and choose LocalFlow.")
                Button("Open Settings") { model.openSettings() }.buttonStyle(Press(kind: .filled))
                Soft("""
                Apple warns that a keyboard with Full Access could pass on what you type. LocalFlow needs it for one thing: to get your text from the \
                app, because Apple keeps a keyboard away from the microphone. The keyboard sends nothing over the internet, and nothing you type is saved.

                Still no Keyboards? Then: Settings → General → Keyboard → Keyboards → Add New Keyboard → LocalFlow. Tap it once more there for Full Access.
                """)
                Button("Done") { dismiss() }.buttonStyle(Press(kind: .tonal))
            }
            .padding(24)
        }
        .background(Look.card.ignoresSafeArea())
        .presentationDragIndicator(.visible)
    }

    private func step(_ number: Int, _ text: String) -> some View {
        HStack(alignment: .top, spacing: 14) {
            Text("\(number)").sized(15, .semibold, like: .subheadline).foregroundStyle(Look.onTonal).padding(8)
                .background(Look.tonal, in: .circle)
            Text(text).sized(16).foregroundStyle(Look.text).fixedSize(horizontal: false, vertical: true).padding(.top, 6)
        }
        .accessibilityElement(children: .combine)
    }

    private func row(_ text: String) -> some View {
        HStack {
            Text(text).sized(16).foregroundStyle(Look.text)
            Spacer()
            Capsule().fill(Look.good).frame(width: 48, height: 28)
                .overlay(alignment: .trailing) { Circle().fill(.white).padding(3) }
        }
        .padding(.horizontal, 16).padding(.vertical, 12)
    }
}
