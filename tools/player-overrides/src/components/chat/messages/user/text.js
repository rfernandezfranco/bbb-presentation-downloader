import React from 'react';
import PropTypes from 'prop-types';
import { sanitize } from 'utils/sanitize';

const propTypes = {
  active: PropTypes.bool,
  text: PropTypes.string,
};

const defaultProps = {
  active: false,
  text: '',
};

const Text = ({
  active,
  text,
}) => {
  return (
    <div
      className='text-vanilla'
      dangerouslySetInnerHTML={{ __html: sanitize(text) }}
    />
  );
};

Text.propTypes = propTypes;
Text.defaultProps = defaultProps;

export default Text;
