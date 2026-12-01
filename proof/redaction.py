from runtime import BusinessError, object_value


DISPLAY_FIELDS = ('width', 'height', 'pixels')


def project_display(artwork):
    artwork = object_value(artwork, 'artwork')
    width, height, pixels = (artwork.get(field) for field in DISPLAY_FIELDS)
    if type(width) is not int or type(height) is not int or not (1 <= width <= 256 and 1 <= height <= 256):
        raise BusinessError('invalid_display', 422, field='dimensions')
    if not isinstance(pixels, list) or len(pixels) != height:
        raise BusinessError('invalid_display', 422, field='rows')
    visible = []
    for row in pixels:
        if not isinstance(row, list) or len(row) != width:
            raise BusinessError('invalid_display', 422, field='columns')
        if any(type(pixel) is not int or not 0 <= pixel <= 255 for pixel in row):
            raise BusinessError('invalid_display', 422, field='pixels')
        visible.append(list(row))
    return {'width': width, 'height': height, 'pixels': visible}
