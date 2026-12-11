import io
import os
import tempfile

from kivy.utils import platform
from kivy.core.image import Image as CoreImage


class PDFViewer:
    def init(self, data):
        self.data = data

        if platform == "android":
            from jnius import autoclass

            self.Renderer = autoclass(
                "android.graphics.pdf.PdfRenderer"
            )
            self.PFD = autoclass(
                "android.os.ParcelFileDescriptor"
            )
            self.File = autoclass("java.io.File")

            activity = autoclass(
                "org.kivy.android.PythonActivity"
            ).mActivity

            folder = str(activity.getCacheDir().getAbsolutePath())

            with tempfile.NamedTemporaryFile(
                suffix=".pdf", dir=folder, delete=False
            ) as file:
                file.write(data)
                self.path = file.name

            try:
                descriptor = self.PFD.open(
                    self.File(self.path),
                    self.PFD.MODE_READ_ONLY
                )
                try:
                    self.pdf = self.Renderer(descriptor)
                except Exception:
                    descriptor.close()
                    raise

                self.count = self.pdf.getPageCount()
            except Exception:
                os.remove(self.path)
                raise

        else:
            import fitz

            self.pdf = fitz.open(
                stream=data, filetype="pdf"
            )
            self.count = len(self.pdf)

    def len(self):
        return self.count

    def render(self, index):
        if platform == "android":
            from jnius import autoclass

            Bitmap = autoclass("android.graphics.Bitmap")
            Config = autoclass("android.graphics.Bitmap$Config")
            Format = autoclass(
                "android.graphics.Bitmap$CompressFormat"
            )
            Stream = autoclass("java.io.ByteArrayOutputStream")

            page = self.pdf.openPage(index)

            try:
                scale = min(
                    2,
                    1800 / max(page.getWidth(), page.getHeight())
                )

                bitmap = Bitmap.createBitmap(
                    max(1, int(page.getWidth() * scale)),
                    max(1, int(page.getHeight() * scale)),
                    Config.ARGB_8888
                )

                try:
                    bitmap.eraseColor(-1)

                    page.render(
                        bitmap, None, None, 1
                    )

                    stream = Stream()
                    bitmap.compress(Format.PNG, 100, stream)

                    data = bytes(
                        int(b) & 255
                        for b in stream.toByteArray()
                    )
                    stream.close()
                finally:
                    bitmap.recycle()
            finally:
                page.close()

        else:
            import fitz

            page = self.pdf[index]

            scale = min(
                2,
                1800 / max(page.rect.width, page.rect.height)
            )

            pix = page.get_pixmap(
                matrix=fitz.Matrix(scale, scale)
            )

            data = pix.tobytes("png")

        return CoreImage(
            io.BytesIO(data), ext="png"
        ).texture

    def close(self):
        self.pdf.close()

        if platform == "android":
            if os.path.exists(self.path):
                os.remove(self.path)