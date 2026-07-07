from typing import Any, NoReturn, SupportsIndex
from .errors import Error

type Errors = list[Error]

type TranslationItem = tuple[dict[str, dict[str, Any]], Errors, Errors]
type Transformed = TranslationItem

type Token = str | int

class WrongGroup(list):
  def __init__(self, key: str | bool, errors: list[Any]) -> None:
    self.append(key)
    self.append(errors)

  def append(self, object: Any) -> None | NoReturn:
    if len(self) == 2:
      raise Exception("Appending not allowed")
    
    super().append(object)
  
  def pop(self, index: SupportsIndex = -1) -> NoReturn:
    raise Exception("Popping not allowed")
