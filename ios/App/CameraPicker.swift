import SwiftUI
import UIKit
import UniformTypeIdentifiers

/// The system camera. Each photo or video taken is handed back ready to send.
struct CameraPicker: UIViewControllerRepresentable {
    let taken: (PreparedFile) -> Void
    @Environment(\.dismiss) private var dismiss

    func makeUIViewController(context: Context) -> UIImagePickerController {
        let picker = UIImagePickerController()
        picker.sourceType = .camera
        picker.mediaTypes = [UTType.image.identifier, UTType.movie.identifier]
        picker.videoQuality = .typeHigh
        picker.delegate = context.coordinator
        return picker
    }

    func updateUIViewController(_ picker: UIImagePickerController, context: Context) {}

    func makeCoordinator() -> Coordinator { Coordinator(self) }

    final class Coordinator: NSObject, UIImagePickerControllerDelegate, UINavigationControllerDelegate {
        let parent: CameraPicker
        init(_ parent: CameraPicker) { self.parent = parent }

        func imagePickerController(_ picker: UIImagePickerController,
                                   didFinishPickingMediaWithInfo info: [UIImagePickerController.InfoKey: Any]) {
            if let movie = info[.mediaURL] as? URL {
                let ext = movie.pathExtension.isEmpty ? "mov" : movie.pathExtension.lowercased()
                let name = "video." + ext
                if let dest = try? ItemLoader.tempFolder().appendingPathComponent(name),
                   (try? FileManager.default.copyItem(at: movie, to: dest)) != nil {
                    parent.taken(.temp(dest, name: name))
                }
            } else if let image = info[.originalImage] as? UIImage,
                      let data = image.jpegData(compressionQuality: 0.92),
                      let file = try? ItemLoader.write(data, name: "photo.jpg") {
                parent.taken(file)
            }
            parent.dismiss()
        }

        func imagePickerControllerDidCancel(_ picker: UIImagePickerController) {
            parent.dismiss()
        }
    }
}
