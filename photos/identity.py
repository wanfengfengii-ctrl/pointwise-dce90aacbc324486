from dataclasses import dataclass

from runtime import object_value, text


@dataclass(frozen=True)
class PhotoKey:
    photo_id: str
    revision_id: str

    def as_dict(self):
        return {'photo_id': self.photo_id, 'revision_id': self.revision_id}


def parse_photo_key(value):
    fields = object_value(value, 'photo_key')
    return PhotoKey(text(fields.get('photo_id'), 'photo_id'),
                    text(fields.get('revision_id'), 'revision_id'))


def validate_credit(value):
    return text(value, 'credit', maximum=300)


def same_photo(first, second):
    return first.photo_id == second.photo_id
