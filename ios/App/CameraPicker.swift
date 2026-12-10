import ImageIO
import SwiftUI
import UIKit
import UniformTypeIdentifiers

/// The system camera. Each photo or video taken is handed back ready to send
/// (nil = it could not be saved).
struct CameraPicker: UIViewControllerRepresentable {
    let taken: (PreparedFile?) -> Void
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
            parent.taken(save(info))
            parent.dismiss()
        }

        /// The video file as recorded, or the photo as JPEG with the camera's EXIF kept.
        /// nil when it could not be saved.
        private func save(_ info: [UIImagePickerController.InfoKey: Any]) -> PreparedFile? {
            if let movie = info[.mediaURL] as? URL {
                let ext = movie.pathExtension.isEmpty ? "mov" : movie.pathExtension.lowercased()
                let name = "video." + ext
                return try? ItemLoader.copy(movie, name: name)
            }
            guard let image = info[.originalImage] as? UIImage else { return nil }
            var data: Data?
            if let cg = image.cgImage {
                // The raw camera image plus its own metadata (which carries the orientation).
                var props = (info[.mediaMetadata] as? [String: Any]) ?? [:]
                props[kCGImageDestinationLossyCompressionQuality as String] = 0.92
                let out = NSMutableData()
                if let dest = CGImageDestinationCreateWithData(out, UTType.jpeg.identifier as CFString, 1, nil) {
                    CGImageDestinationAddImage(dest, cg, props as CFDictionary)
                    if CGImageDestinationFinalize(dest) { data = out as Data }
                }
            }
            guard let bytes = data ?? image.jpegData(compressionQuality: 0.92) else { return nil }
            return try? ItemLoader.write(bytes, name: "photo.jpg")
        }

        func imagePickerControllerDidCancel(_ picker: UIImagePickerController) {
            parent.dismiss()
        }
    }
}
